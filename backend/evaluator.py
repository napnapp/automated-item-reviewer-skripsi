"""
evaluator.py — Automated Item Reviewer (Program Gabungan)
==========================================================
Mendukung DUA pendekatan evaluasi :

  Pendekatan 1 — SBERT + mT5
    Alur: Preprocessing → SBERT Embedding → Cosine Similarity →
          Threshold (≥0.80/0.70/<0.70) → mT5 Rekomendasi → ROUGE-1

  Pendekatan 2 — mT5 Langsung
    Alur: Preprocessing → SBERT ambil konteks →
          mT5 evaluasi + rekomendasi sekaligus → ROUGE-1

Batas Input:
  - Soal    : maks 1000 karakter
  - Jawaban : maks 800 karakter
  - File    : maks 5 file, tiap file maks 500 soal

"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from evaluate import load as load_metric
from rouge_score import rouge_scorer
from sentence_transformers import SentenceTransformer #SBERT
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

from .data_loader import load_qa_spreadsheets, load_reference_corpus

# ─── Batas Input (akan divalidasi di API layer) ───────────────────────────────
MAX_SOAL_CHARS    = 1000    # maks karakter butir soal
MAX_JAWABAN_CHARS = 800    # maks karakter kunci jawaban
MAX_FILES         = 5      # maks file upload per sesi
MAX_ITEMS_PER_FILE = 500   # maks soal per file

# ─── Threshold & Konstanta ────────────────────────────────────────────────────
THRESHOLD_ACCEPT  = 0.80
THRESHOLD_REVISE  = 0.70
QUESTION_WEIGHT   = 0.55
ANSWER_WEIGHT     = 0.45
ANSWER_MIN_ACCEPT = 0.75
ANSWER_MIN_REVISE = 0.45
SHORT_ANS_LIMIT   = 4

# Threshold ROUGE-1 untuk Pendekatan 2
ROUGE_ACCEPT = 0.35
ROUGE_REVISE = 0.20

SBERT_MODEL = 'sentence-transformers/all-MiniLM-L6-v2'
MT5_MODEL   = 'google/mt5-small'


@dataclass
class Artifacts:
    # Wadah semua data dan model yang sudah dimuat.
    # Fungsi evaluasi cukup menerima satu objek `art`, bukan mengirim dataset,
    # embedding, tokenizer, dan model satu per satu.
    qa_df:         pd.DataFrame
    qa_embeddings: np.ndarray
    reference_df:  pd.DataFrame
    sbert:         SentenceTransformer
    tokenizer:     AutoTokenizer
    mt5:           AutoModelForSeq2SeqLM


@lru_cache(maxsize=1)
# Memuat metric ROUGE dari Hugging Face untuk menilai kemiripan teks.
# Cache dipakai supaya metric tidak dimuat berulang-ulang.
def load_rouge_metric():
    """Load metric ROUGE dari Hugging Face evaluate sekali saja."""
    return load_metric('rouge')


@lru_cache(maxsize=1)
def load_artifacts(data_dir: str) -> Artifacts:
    # Memanggil dataset dan model utama program.
    # 1. SBERT dipanggil dengan `SentenceTransformer(SBERT_MODEL)`.
    # 2.mT5 dipanggil dengan `AutoTokenizer.from_pretrained(MT5_MODEL)` dan
    # 3.`AutoModelForSeq2SeqLM.from_pretrained(MT5_MODEL)`.
    # 4. `@lru_cache(maxsize=1)` membuat model hanya dimuat sekali, sehingga
    # 5.request berikutnya lebih cepat dan tidak download/load ulang.
    path = Path(data_dir)
    qa_df        = load_qa_spreadsheets(path)
    reference_df = load_reference_corpus(path)
    sbert        = SentenceTransformer(SBERT_MODEL) #manggil SBERT 
    embeddings   = sbert.encode(
        qa_df['search_text'].tolist(),
        convert_to_numpy=True, show_progress_bar=False, normalize_embeddings=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(MT5_MODEL)
    mt5       = AutoModelForSeq2SeqLM.from_pretrained(MT5_MODEL)
    return Artifacts(qa_df, embeddings, reference_df, sbert, tokenizer, mt5)


# ─── Validasi Input ───────────────────────────────────────────────────────────

# Memecah input soal dan jawaban bernomor.
# Contoh: "1. soal A" dipasangkan dengan "1. jawaban A".
def _parse_numbered(soal_text: str, jawaban_text: str) -> list[tuple[str,str]]:
    """Parse input bernomor: '1. soal\n2. soal' + '1. jwb\n2. jwb' → list pairs."""
    num_pat = re.compile(r'^\s*(\d+)[.)\s]+(.+)', re.MULTILINE)
    def extract(text: str) -> dict[int,str]:
        ms = list(num_pat.finditer(text))
        if not ms: return {}
        result = {}
        for i,m in enumerate(ms):
            nomor = int(m.group(1))
            start = m.start(2)
            end   = ms[i+1].start() if i+1 < len(ms) else len(text)
            result[nomor] = text[start:end].strip().strip('\n').strip()
        return result
    sm = extract(soal_text); jm = extract(jawaban_text)
    if sm and jm:
        noms = sorted(set(sm.keys()) & set(jm.keys()))
        if noms:
            return [(sm[n], jm[n]) for n in noms if sm[n].strip() and jm[n].strip()]
    return [(soal_text.strip(), jawaban_text.strip())]

# Validasi input manual dari user.
# Fungsi ini memastikan soal dan jawaban tidak kosong serta tidak melewati batas karakter.
def validate_input(soal: str, jawaban: str) -> tuple[str, str]:
    """
    Validasi dan trim input soal & jawaban.
    Raises ValueError jika input tidak memenuhi syarat.
    """
    soal    = str(soal or '').strip()
    jawaban = str(jawaban or '').strip()

    def repetitive_reason(label: str, value: str) -> str:
        text = re.sub(r'\s+', ' ', str(value or '').strip().lower())
        if len(text) < 180:
            return ''
        parts = [
            p.strip(' .,!?:;"\'()[]{}')
            for p in re.split(r'[.!?]+', text)
            if len(p.strip()) >= 20
        ]
        if len(parts) >= 3:
            counts = {p: parts.count(p) for p in set(parts)}
            repeated = max(counts.values())
            if repeated >= 3 and repeated / len(parts) >= 0.6:
                return (
                    f'Input {label} terlalu berulang. Masukkan teks yang sesuai ketentuan, '
                    'tidak berupa pengulangan kalimat yang sama.'
                )

        words = text.split()
        if len(words) >= 40:
            unique_ratio = len(set(words)) / len(words)
            if unique_ratio < 0.22:
                return (
                    f'Input {label} terlalu berulang. Masukkan teks yang sesuai ketentuan, '
                    'tidak berupa pengulangan kata atau kalimat yang sama.'
                )
        return ''

    if not soal:
        raise ValueError('Butir soal tidak boleh kosong.')
    if not jawaban:
        raise ValueError('Kunci jawaban tidak boleh kosong.')
    if len(soal) < 5:
        raise ValueError('Input soal terlalu pendek. Masukkan butir soal minimal 5 karakter dan memiliki konteks yang jelas.')
    if len(jawaban) < 2:
        raise ValueError('Input jawaban terlalu pendek. Masukkan kunci jawaban minimal 2 karakter dan memiliki makna yang jelas.')
    spam_reason = repetitive_reason('soal', soal) or repetitive_reason('jawaban', jawaban)
    if spam_reason:
        raise ValueError(spam_reason)
    if len(soal) > MAX_SOAL_CHARS:
        raise ValueError(
            f'Butir soal melebihi batas maksimal {MAX_SOAL_CHARS} karakter '
            f'(saat ini: {len(soal)} karakter).'
        )
    if len(jawaban) > MAX_JAWABAN_CHARS:
        raise ValueError(
            f'Kunci jawaban melebihi batas maksimal {MAX_JAWABAN_CHARS} karakter '
            f'(saat ini: {len(jawaban)} karakter).'
        )
    return soal, jawaban


# ─── Utilitas Teks ────────────────────────────────────────────────────────────
def _clean(text: str) -> str:
    # Membersihkan teks: huruf kecil, hilangkan tanda baca, dan rapikan spasi.
    text = str(text or '').strip().lower()
    text = re.sub(r'[^\w\s]', ' ', text, flags=re.UNICODE)
    return re.sub(r'\s+', ' ', text).strip()

def _overlap(a: str, b: str) -> float:
    # Menghitung persentase kata pada teks B yang juga muncul di teks A.
    ta, tb = set(_clean(a).split()), set(_clean(b).split())
    return len(ta & tb) / len(tb) if tb else 0.0

def _sem_sim(model: SentenceTransformer, a: str, b: str) -> float:
    # Menghitung kemiripan makna dua teks memakai embedding SBERT.
    a, b = str(a or '').strip(), str(b or '').strip()
    if not a or not b: return 0.0
    embs = model.encode([a, b], convert_to_numpy=True,
                        show_progress_bar=False, normalize_embeddings=True)
    return float(max(0.0, np.clip(np.dot(embs[0], embs[1]), -1.0, 1.0)))


def _lexical_answer_match(user_answer: str, ref_answer: str) -> float:
    # Mengecek kecocokan kata antara jawaban guru dan jawaban acuan.
    # Ini membantu kasus jawaban pendek yang kadang kurang stabil jika hanya
    # dinilai dari embedding.
    ua = _clean(user_answer)
    ra = _clean(ref_answer)
    if not ua or not ra:
        return 0.0
    if ua == ra:
        return 1.0
    su, sr = set(ua.split()), set(ra.split())
    if not su or not sr:
        return 0.0
    inter = len(su & sr)
    if inter == 0:
        return 0.0
    return inter / max(1, min(len(su), len(sr)))


# Mencari kandidat materi acuan yang paling mirip dengan soal dan jawaban user.
# SBERT dipakai untuk menghitung kemiripan pertanyaan, lalu jawaban ikut dipertimbangkan.
#  Sebelumnya sistem terlalu bergantung pada kemiripan pertanyaan, sehingga
#   kadang chunk yang terambil hanya mirip kata kunci di soal tetapi jawaban
#   acuannya justru jauh. Di sini ranking ikut mempertimbangkan kecocokan
#   jawaban supaya acuan dan saran revisinya lebih masuk akal.
def _rank_candidates(art: Artifacts, filt: pd.DataFrame, soal: str, jawaban: str) -> pd.DataFrame:

    idx = filt.index.to_numpy()
    q_emb = art.sbert.encode([soal.strip()], convert_to_numpy=True,                      #*Cosine Similarity perhitungan
                             show_progress_bar=False, normalize_embeddings=True)
    filt = filt.copy()
    filt['q_sim'] = np.dot(art.qa_embeddings[idx], q_emb[0])                            #*Cosine Similarity perhitungan

    user_answer = str(jawaban or '').strip()
    if not user_answer:
        filt['a_hint'] = 0.0
        filt['retrieval_score'] = filt['q_sim']
        return filt.sort_values('retrieval_score', ascending=False)

    ref_answers = filt['jawaban'].fillna('').astype(str).tolist()
    if ref_answers:
        ans_embs = art.sbert.encode(ref_answers, convert_to_numpy=True,
                                    show_progress_bar=False, normalize_embeddings=True)
        user_ans_emb = art.sbert.encode([user_answer], convert_to_numpy=True,
                                        show_progress_bar=False, normalize_embeddings=True)[0]
        a_sem = np.dot(ans_embs, user_ans_emb)
    else:
        a_sem = np.zeros(len(filt), dtype=float)

    a_lex = np.array([_lexical_answer_match(user_answer, ref) for ref in ref_answers], dtype=float)
    a_hint = np.clip(0.65 * a_sem + 0.35 * a_lex, 0.0, 1.0)

    ans_words = len(_clean(user_answer).split())
    answer_weight = 0.45 if ans_words <= SHORT_ANS_LIMIT else 0.35
    question_weight = 1.0 - answer_weight

    filt['a_hint'] = a_hint
    filt['retrieval_score'] = np.clip(question_weight * filt['q_sim'] + answer_weight * filt['a_hint'], 0.0, 1.0)
    return filt.sort_values(['retrieval_score', 'q_sim', 'a_hint'], ascending=False)


# ─── ROUGE-1 ─────────────────────────────────────────────────────────────────
# Menghitung ROUGE-1 antara teks prediksi dan teks acuan.
# Di program ini ROUGE dipakai untuk mengukur kemiripan rekomendasi/model dengan acuan.
def rouge1(hyp: str, ref: str) -> dict:
    """
    ROUGE-1 memakai library Hugging Face `evaluate`.
    Precision dan recall tetap disediakan memakai `rouge_score` agar format
    output API tidak berubah.
    """
    hyp = str(hyp or '').strip()
    ref = str(ref or '').strip()
    if not hyp or not ref:
        return {'recall': 0.0, 'precision': 0.0, 'f': 0.0}

    rouge_metric = load_rouge_metric()
    rouge_scores = rouge_metric.compute(
        predictions=[hyp],
        references=[ref],
        use_aggregator=False,
    )
    scorer = rouge_scorer.RougeScorer(['rouge1'], use_stemmer=False)
    detailed = scorer.score(ref, hyp)['rouge1']

    rouge1_f = float(rouge_scores.get('rouge1', [0.0])[0] or 0.0)
    return {
        'recall': round(float(detailed.recall), 4),
        'precision': round(float(detailed.precision), 4),
        'f': round(rouge1_f, 4),
    }


# ─── Skor Jawaban ─────────────────────────────────────────────────────────────
def _answer_score(sbert: SentenceTransformer, user: str,
                  ref: str, ctx: str) -> tuple[float, dict]:
    # Menghasilkan skor jawaban.
    # Skor ini menggabungkan exact match, overlap kata, kemiripan dengan jawaban
    # acuan, dan kemiripan dengan konteks materi.
    nu, nr = _clean(user), _clean(ref)
    if not nu or not nr:
        return 0.0, {'exact':0.,'overlap':0.,'sem_ref':0.,'sem_ctx':0.}
    exact    = 1.0 if nu == nr else 0.0
    overlap  = _overlap(user, ref)
    sem_ref  = _sem_sim(sbert, user, ref)
    sem_ctx  = _sem_sim(sbert, user, ctx)
    ref_len  = len(nr.split())
    if ref_len <= SHORT_ANS_LIMIT:
        if exact == 1.0:             score = max(0.95, sem_ref)
        elif overlap >= 0.75:        score = max(0.70, min(0.89, .55*sem_ref+.45*overlap))
        else:                        score = min(0.35, .25*sem_ref+.10*sem_ctx)
    else:
        score = .55*sem_ref + .30*overlap + .15*sem_ctx
    return float(max(0., min(1., score))), {
        'exact': exact, 'overlap': float(overlap),
        'sem_ref': float(sem_ref), 'sem_ctx': float(sem_ctx),
    }


# ─── Klasifikasi Status ───────────────────────────────────────────────────────
def classify(final: float, ans: float) -> str:
    # Mengubah skor akhir menjadi status: Relevan, Direvisi, atau Tidak Relevan.
    if ans < ANSWER_MIN_REVISE:                                 return 'Tidak Relevan'
    if final >= THRESHOLD_ACCEPT and ans >= ANSWER_MIN_ACCEPT:  return 'Relevan'
    if final >= THRESHOLD_REVISE:                               return 'Direvisi'
    return 'Tidak Relevan'


# ─── Analisis ─────────────────────────────────────────────────────────────────
def _analysis_p1(final, q, a, status, mapel, kelas, ctx, ref_ans) -> str:
    # Membuat kalimat analisis untuk hasil Pendekatan 1 (SBERT + mT5).
    if status == 'Relevan':
        v = 'Soal dan jawaban sudah sesuai dengan materi referensi BSE.'
    elif a < ANSWER_MIN_REVISE:
        v = f'Pertanyaan dikenali tetapi jawaban tidak sesuai acuan: {ref_ans}.'
    elif status == 'Direvisi':
        v = f'Pertanyaan mengarah ke materi yang benar, jawaban perlu disesuaikan dengan acuan: {ref_ans}.'
    else:
        v = 'Kesesuaian soal dan jawaban dengan materi BSE masih rendah.'
    return (f'[SBERT + mT5] Dataset {mapel} Kelas {kelas}. '
            f'Skor akhir: {final*100:.2f}% | Skor pertanyaan: {q*100:.2f}% | '
            f'Skor jawaban: {a*100:.2f}%. Status: {status}. {v} '
            f'Materi relevan dari buku: {ctx[:250]}')

def _analysis_p2(rouge_f, status, mapel, kelas, ctx) -> str:
    # Membuat kalimat analisis untuk hasil Pendekatan 2 (mT5 Langsung).
    return (f'[mT5 Langsung] Dataset {mapel} Kelas {kelas}. '
            f'mT5 memproses materi BSE + soal + jawaban dalam satu prompt terpadu. '
            f'ROUGE-1 F: {rouge_f*100:.2f}%. Status berdasarkan ROUGE-1: {status}. '
            f'Materi relevan dari buku: {ctx[:250]}')


# ─── Rekomendasi Perbaikan ────────────────────────────────────────────────────
def _clip(text: str, n: int = 220) -> str:
    # Memotong teks agar rekomendasi tidak terlalu panjang di tampilan UI.
    text = re.sub(r'\s+', ' ', str(text or '').strip())
    return text if len(text) <= n else text[:n].rstrip() + '...'

# Membuat rekomendasi revisi yang rapi dan mudah dibaca guru.
# Jika ada pertanyaan acuan atau output mT5 yang bagus, itu dipakai sebagai dasar revisi.
def _smart_recommend(mapel, kelas, soal, jawaban, ctx,
                     ref_question: str = '', ref_answer: str = '',
                     mt5_question: str = '') -> str:
    """
    Saran revisi dibuat singkat dan langsung bisa dipakai guru.
    Materi relevan sudah ditampilkan terpisah di UI, jadi fungsi ini fokus ke
    contoh soal revisi dan kunci jawabannya.
    """
    ref_question = str(ref_question or '').strip()
    ref_answer   = str(ref_answer or '').strip()
    mt5_question = str(mt5_question or '').strip()

    def tidy(text: str, max_len: int = 180) -> str:
        text = str(text or '').replace('\n', ' ').strip()
        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'^(soal revisi\s*:?|contoh soal\s*:?|kunci jawaban revisi\s*:?|jawaban revisi\s*:?)', '', text, flags=re.I).strip(' -:;,."')
        return _clip(text, max_len)

    def good_q(q: str) -> bool:
        q = tidy(q, 220)
        if len(q) < 8:
            return False
        bad = [
            'berdasarkan materi', 'materi relevan dari buku', 'saran revisi',
            'contoh soal yang lebih sesuai', 'kunci jawaban revisi',
            '<extra_id_', '<pad>', '</s>', '<unk>'
        ]
        q_low = q.lower()
        return not any(b in q_low for b in bad)

    soal_revisi = ''
    if good_q(ref_question):
        soal_revisi = tidy(ref_question, 220)
    elif good_q(mt5_question):
        soal_revisi = tidy(mt5_question, 220)
    else:
        sents = [tidy(s, 160) for s in re.split(r'[.!?]+', str(ctx or '')) if len(tidy(s, 60)) > 20]
        main = sents[0] if sents else tidy(ctx, 150)
        low = main.lower()
        if ' adalah ' in low:
            p = re.split(r' adalah ', main, flags=re.IGNORECASE)
            soal_revisi = f'Apa yang dimaksud dengan {p[0].strip()}?'
        elif ' disebut ' in low:
            p = re.split(r' disebut ', main, flags=re.IGNORECASE)
            soal_revisi = f'Apa sebutan untuk {p[0].strip()}?'
        else:
            soal_revisi = f'Perbaiki soal agar sesuai dengan materi pada kalimat ini: {main}'

    jawaban_revisi = tidy(ref_answer, 140) or tidy(ctx, 140)

    return (
        f'Contoh soal revisi: {soal_revisi}\n'
        f'Kunci jawaban revisi: {jawaban_revisi}'
    )


# Mengambil bagian "soal revisi" dan "kunci jawaban revisi" dari teks rekomendasi.
# Hasilnya dipakai di tampilan upload agar kolom perbaikan bisa dipisahkan.
def _extract_revision_fields(recommendation: str) -> dict[str, str]:
    """Ambil soal dan kunci revisi dari teks rekomendasi agar mudah ditampilkan di UI upload."""
    text = str(recommendation or '').strip()
    if not text:
        return {'soal_perbaikan': '', 'kunci_perbaikan': ''}

    soal_match = re.search(
        r'(?:contoh\s+soal\s+revisi|soal\s+revisi)\s*:\s*(.+?)(?=\n\s*(?:kunci\s+jawaban\s+revisi|jawaban\s+revisi)\s*:|\Z)',
        text,
        flags=re.I | re.S,
    )
    kunci_match = re.search(
        r'(?:kunci\s+jawaban\s+revisi|jawaban\s+revisi)\s*:\s*(.+)$',
        text,
        flags=re.I | re.S,
    )

    def clean(value: str) -> str:
        value = re.sub(r'\s+', ' ', str(value or '')).strip(' -:;')
        return _clip(value, 300)

    return {
        'soal_perbaikan': clean(soal_match.group(1)) if soal_match else '',
        'kunci_perbaikan': clean(kunci_match.group(1)) if kunci_match else '',
    }

def _rule_based(mapel, kelas, soal, jawaban, ctx, ref_question: str = '', ref_answer: str = '') -> str:
    # Fallback rekomendasi jika output mT5 kosong, error, atau kurang valid.
    return _smart_recommend(mapel, kelas, soal, jawaban, ctx,
                             ref_question=ref_question, ref_answer=ref_answer)

def _valid_mt5(text: str) -> bool:
    # Validasi sederhana agar output mT5 tidak berisi token khusus model.
    if not text or len(text.strip()) < 10: return False
    return not any(p in text for p in ['<extra_id_', '<pad>', '</s>', '<unk>'])


# ══════════════════════════════════════════════════════════════════════════════
# PENDEKATAN 1 — SBERT + mT5
# ══════════════════════════════════════════════════════════════════════════════
# Meminta mT5 membuat saran revisi untuk Pendekatan 1.
# Kalau output mT5 kurang bagus, sistem tetap memakai rekomendasi rule-based sebagai pengaman.
def _mt5_recommend(tok, model, mapel, kelas, soal, jawaban, ctx,
                   ref_question: str = '', ref_answer: str = '') -> str:
    """
    mT5 tetap dipakai untuk membantu membuat saran, tetapi output akhirnya
    diamankan dengan pertanyaan/jawaban acuan agar tidak keluar terlalu generik.
    """
    try:
        prompt = (
            f'Perbaiki soal {mapel} kelas {kelas} agar sesuai materi berikut. '
            f'Materi: {ctx[:220].strip()} '
            f'Soal awal: {soal.strip()} '
            f'Jawaban awal: {jawaban.strip()} '
            f'Tulis satu soal revisi yang singkat dan jelas. <extra_id_0>'
        )
        inputs = tok(prompt, return_tensors='pt', truncation=True, max_length=320)
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=64,
                                 num_beams=4, do_sample=False, early_stopping=True)
        raw = tok.decode(out[0], skip_special_tokens=True).strip()
        return _smart_recommend(mapel, kelas, soal, jawaban, ctx,
                                ref_question=ref_question,
                                ref_answer=ref_answer,
                                mt5_question=raw if _valid_mt5(raw) else '')
    except Exception:
        return _smart_recommend(mapel, kelas, soal, jawaban, ctx,
                                ref_question=ref_question,
                                ref_answer=ref_answer)


# Pipeline Pendekatan 1: SBERT + mT5.
# SBERT mencari materi acuan dan menghitung cosine similarity.
# mT5 hanya dipakai untuk membuat rekomendasi jika status belum Relevan.
def _eval_sbert_mt5(art: Artifacts, mapel, kelas, soal, jawaban, top_k=3) -> dict:
    """
    Pipeline Pendekatan 1:
    1. Filter dataset → 2. SBERT encode → 3. Cosine similarity
    4. Hitung skor jawaban → 5. Skor akhir gabungan → 6. Classify
    7. mT5 rekomendasi jika perlu → 8. ROUGE-1
    """
    qa   = art.qa_df
    filt = qa[(qa['mapel'] == mapel) & (qa['kelas'] == int(kelas))].copy()
    if filt.empty:
        # Fallback ke kelas terdekat yang tersedia
        available = sorted(qa[qa['mapel'] == mapel]['kelas'].unique().tolist())
        if not available:
            raise ValueError(f'Tidak ada data untuk mata pelajaran {mapel}.')
        nearest = min(available, key=lambda k: abs(k - int(kelas)))
        filt = qa[(qa['mapel'] == mapel) & (qa['kelas'] == nearest)].copy()
        print(f'[FALLBACK] {mapel} kelas {kelas} tidak tersedia, gunakan kelas {nearest}')

    filt = _rank_candidates(art, filt, soal, jawaban)
    top   = filt.head(top_k)
    best  = top.iloc[0]

    q_score = float(max(0., min(1., best['q_sim'])))
    a_score, a_det = _answer_score(art.sbert, jawaban,
                                   str(best['jawaban']), str(best['context']))
    final  = float(max(0., min(1., QUESTION_WEIGHT*q_score + ANSWER_WEIGHT*a_score)))
    status = classify(final, a_score)

    answer_rouge = rouge1(jawaban, str(best['jawaban']))
    rec, r1 = '', answer_rouge
    if status != 'Relevan':
        rec = _mt5_recommend(art.tokenizer, art.mt5, mapel, int(kelas),
                             soal, jawaban, str(best['context']),
                             ref_question=str(best.get('pertanyaan', '')),
                             ref_answer=str(best.get('jawaban', '')))

    return {
        'pendekatan':           'SBERT + mT5',
        'cosine_similarity':    final,
        'question_similarity':  q_score,
        'answer_similarity':    a_score,
        'status':               status,
        'analysis':             _analysis_p1(final, q_score, a_score, status,
                                             mapel, int(kelas),
                                             str(best['context']), str(best['jawaban'])),
        'top_chunks': [
            {'text': str(r['context']), 'score': float(r.get('retrieval_score', r['q_sim'])),
             'question': str(r['pertanyaan']), 'answer': str(r['jawaban']),
             'reference': str(r.get('referensi', ''))}
            for _, r in top.iterrows()
        ],
        'needs_recommendation': status != 'Relevan',
        'recommendation':       rec,
        'rouge1':               r1,
        'rouge1_answer':        answer_rouge,
        'reference_answer':     str(best['jawaban']),
        'reference_question':   str(best.get('pertanyaan', '')),
        'relevant_material':    str(best.get('context', '')),
        'answer_match_details': a_det,
        'thresholds': {
            'accepted': THRESHOLD_ACCEPT, 'revised': THRESHOLD_REVISE,
            'ans_min_accept': ANSWER_MIN_ACCEPT, 'ans_min_revise': ANSWER_MIN_REVISE,
        },
        'models': {'sbert': SBERT_MODEL, 'mt5': MT5_MODEL},
        'input_limits': {'max_soal_chars': MAX_SOAL_CHARS,
                         'max_jawaban_chars': MAX_JAWABAN_CHARS},
    }


# ══════════════════════════════════════════════════════════════════════════════
# PENDEKATAN 2 — mT5 LANGSUNG
# ══════════════════════════════════════════════════════════════════════════════
# Memanggil mT5 untuk Pendekatan 2.
# Materi, soal, dan jawaban dimasukkan langsung dalam satu prompt.
def _mt5_direct(tok, model, mapel, kelas, soal, jawaban, ctx) -> str:
    """
    mT5 Pendekatan 2: evaluator + generator sekaligus.
    Prompt: materi + soal + jawaban dalam satu konteks terpadu.
    """
    try:
        prompt = (f'Evaluasi soal {mapel} kelas {kelas}. '
                  f'Materi: {ctx[:300].strip()} '
                  f'Soal: {soal} '
                  f'Jawaban: {jawaban} '
                  f'<extra_id_0>')
        inputs = tok(prompt, return_tensors='pt', truncation=True, max_length=512)
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=120, num_beams=4,
                                 do_sample=False, early_stopping=True,
                                 no_repeat_ngram_size=3)
        raw = tok.decode(out[0], skip_special_tokens=True).strip()
        if _valid_mt5(raw) and len(raw) > 15:
            return raw
        return _rule_based(mapel, kelas, soal, jawaban, ctx)
    except Exception:
        return _rule_based(mapel, kelas, soal, jawaban, ctx)


# Pipeline Pendekatan 2: mT5 Langsung.
# SBERT hanya membantu mengambil konteks materi, lalu mT5 menghasilkan evaluasi/rekomendasi.
def _eval_mt5_direct(art: Artifacts, mapel, kelas, soal, jawaban, top_k=3) -> dict:
    """
    Pipeline Pendekatan 2:
    1. Filter dataset → 2. SBERT ambil konteks (bukan scoring)
    3. mT5 evaluasi + rekomendasi sekaligus
    4. ROUGE-1 sebagai metrik utama → tentukan status
    """
    qa   = art.qa_df
    filt = qa[(qa['mapel'] == mapel) & (qa['kelas'] == int(kelas))].copy()
    if filt.empty:
        # Fallback ke kelas terdekat yang tersedia
        available = sorted(qa[qa['mapel'] == mapel]['kelas'].unique().tolist())
        if not available:
            raise ValueError(f'Tidak ada data untuk mata pelajaran {mapel}.')
        nearest = min(available, key=lambda k: abs(k - int(kelas)))
        filt = qa[(qa['mapel'] == mapel) & (qa['kelas'] == nearest)].copy()
        print(f'[FALLBACK] {mapel} kelas {kelas} tidak tersedia, gunakan kelas {nearest}')

    filt = _rank_candidates(art, filt, soal, jawaban)
    top   = filt.head(top_k)
    best  = top.iloc[0]
    ctx   = str(best['context'])

    mt5_out = _mt5_direct(art.tokenizer, art.mt5, mapel, int(kelas),
                          soal, jawaban, ctx)
    r1      = rouge1(mt5_out, ctx)
    rf      = r1['f']

    if rf >= ROUGE_ACCEPT:
        status, proxy = 'Relevan', min(0.95, 0.80 + rf*0.3)
    elif rf >= ROUGE_REVISE:
        status, proxy = 'Direvisi', min(0.79, 0.70 + rf*0.4)
    else:
        status, proxy = 'Tidak Relevan',  max(0.10, rf*1.5)

    q_sim = float(max(0., min(1., float(best.get('q_sim', 0.0)))))

    return {
        'pendekatan':           'mT5 Langsung',
        'cosine_similarity':    round(proxy, 4),
        'question_similarity':  q_sim,
        'answer_similarity':    rf,
        'status':               status,
        'analysis':             _analysis_p2(rf, status, mapel, int(kelas), ctx),
        'top_chunks': [
            {'text': str(r['context']), 'score': float(r.get('retrieval_score', r.get('q_sim', 0.0))),
             'question': str(r['pertanyaan']), 'answer': str(r['jawaban']),
             'reference': str(r.get('referensi', ''))}
            for _, r in top.iterrows()
        ],
        'needs_recommendation': status != 'Relevan',
        'recommendation':       mt5_out if status != 'Relevan' else '',
        'rouge1':               r1,
        'reference_answer':     str(best['jawaban']),
        'reference_question':   str(best.get('pertanyaan', '')),
        'relevant_material':    str(best.get('context', '')),
        'answer_match_details': {'rouge1_recall': r1['recall'],
                                 'rouge1_precision': r1['precision'],
                                 'rouge1_f': rf},
        'thresholds': {'rouge_accept': ROUGE_ACCEPT, 'rouge_revise': ROUGE_REVISE},
        'models': {'sbert': SBERT_MODEL, 'mt5': MT5_MODEL},
        'input_limits': {'max_soal_chars': MAX_SOAL_CHARS,
                         'max_jawaban_chars': MAX_JAWABAN_CHARS},
    }


# ══════════════════════════════════════════════════════════════════════════════
# PUBLIC API
# ══════════════════════════════════════════════════════════════════════════════
# Fungsi utama untuk evaluasi satu soal dari endpoint `/api/evaluate`.
# Fungsi ini memilih apakah memakai pipeline `sbert_mt5` atau `mt5_langsung`.
def evaluate_item(data_dir: str, mapel: str, kelas: int,
                  soal: str, jawaban: str,
                  pendekatan: str = 'sbert_mt5',
                  top_k: int = 3) -> dict[str, Any]:
    """Evaluasi soal — support input tunggal dan format bernomor (1. soal...)."""
    soal, jawaban = validate_input(soal, jawaban)
    art   = load_artifacts(data_dir)
    pairs = _parse_numbered(soal, jawaban)
    if len(pairs) == 1:
        s, j = pairs[0]
        if pendekatan == 'mt5_langsung':
            return _eval_mt5_direct(art, mapel, kelas, s, j, top_k)
        return _eval_sbert_mt5(art, mapel, kelas, s, j, top_k)
    # Multi — evaluasi semua nomor
    results = []
    for i, (s, j) in enumerate(pairs, 1):
        try:
            r = (_eval_mt5_direct(art, mapel, kelas, s, j, top_k)
                 if pendekatan == 'mt5_langsung'
                 else _eval_sbert_mt5(art, mapel, kelas, s, j, top_k))
            r.update({'nomor': i, 'soal_input': s, 'jawaban_input': j})
        except Exception as e:
            r = {'nomor': i, 'soal_input': s, 'jawaban_input': j,
                 'error': str(e), 'status': 'Error',
                 'cosine_similarity': 0.0, 'top_chunks': [],
                 'recommendation': '', 'reference_answer': ''}
        results.append(r)
    return {'multi_result': True, 'total': len(results),
            'items': results, 'pendekatan': pendekatan}


# Menjalankan dua pendekatan sekaligus untuk membandingkan hasil.
# Ini dipakai pada tab perbandingan saat demo/uji program.
def evaluate_both(data_dir: str, mapel: str, kelas: int,
                  soal: str, jawaban: str,
                  top_k: int = 3) -> dict[str, Any]:
    """
    Jalankan KEDUA pendekatan sekaligus dan kembalikan perbandingan.
    Digunakan di Tab Perbandingan untuk demo kepada penguji.
    """
    soal, jawaban = validate_input(soal, jawaban)
    pairs = _parse_numbered(soal, jawaban)
    soal, jawaban = pairs[0]
    art = load_artifacts(data_dir)
    p1  = _eval_sbert_mt5(art, mapel, kelas, soal, jawaban, top_k)
    p2  = _eval_mt5_direct(art, mapel, kelas, soal, jawaban, top_k)
    return {
        'sbert_mt5':    p1,
        'mt5_langsung': p2,
        'perbandingan': {
            'skor_sbert_mt5':       p1['cosine_similarity'],
            'skor_mt5_langsung':    p2['cosine_similarity'],
            'status_sbert_mt5':     p1['status'],
            'status_mt5_langsung':  p2['status'],
            'rouge1_sbert_mt5':     p1.get('rouge1', {}),
            'rouge1_mt5_langsung':  p2.get('rouge1', {}),
            'selisih_skor':         round(abs(p1['cosine_similarity'] -
                                              p2['cosine_similarity']), 4),
            'kesimpulan': (
                'Kedua pendekatan menghasilkan status yang sama: ' + p1['status'] + '.'
                if p1['status'] == p2['status']
                else f'Pendekatan 1 (SBERT+mT5): {p1["status"]} | '
                     f'Pendekatan 2 (mT5 Langsung): {p2["status"]}.'
            ),
        },
        'input_limits': {
            'max_soal_chars':     MAX_SOAL_CHARS,
            'max_jawaban_chars':  MAX_JAWABAN_CHARS,
            'max_files':          MAX_FILES,
            'max_items_per_file': MAX_ITEMS_PER_FILE,
        },
    }


# Mengevaluasi banyak soal dari file upload.
# Setiap item diproses satu per satu lalu dirangkum jumlah Relevan/Direvisi/Tidak Relevan.
def evaluate_uploaded_items(data_dir: str, items: list[dict],
                             pendekatan: str = 'sbert_mt5',
                             top_k: int = 3) -> dict[str, Any]:
    """
    Evaluasi batch soal dari file upload guru.
    Batas: MAX_FILES file, MAX_ITEMS_PER_FILE soal per file.
    """
    # Batasi jumlah item
    items = items[:MAX_FILES * MAX_ITEMS_PER_FILE]

    art  = load_artifacts(data_dir)
    rows = []
    for idx, item in enumerate(items, 1):
        mapel   = str(item.get('mapel', 'PKN')).strip()
        kelas   = int(item.get('kelas', 4))
        soal    = str(item.get('soal', '')).strip()
        jawaban = str(item.get('jawaban', '')).strip()
        if not soal or not jawaban: continue

        # Trim ke batas maksimal
        soal    = soal[:MAX_SOAL_CHARS]
        jawaban = jawaban[:MAX_JAWABAN_CHARS]

        try:
            result = (_eval_mt5_direct(art, mapel, kelas, soal, jawaban, top_k)
                      if pendekatan == 'mt5_langsung'
                      else _eval_sbert_mt5(art, mapel, kelas, soal, jawaban, top_k))
        except Exception as e:
            result = {
                'cosine_similarity': 0.0, 'question_similarity': 0.0,
                'answer_similarity': 0.0, 'status': 'Tidak Relevan',
                'analysis': f'Error: {e}', 'recommendation': '',
                'rouge1': {}, 'reference_answer': '',
            }

        r1 = result.get('rouge1', {})
        revision = _extract_revision_fields(result.get('recommendation', ''))
        rows.append({
            'nomor':            int(item.get('nomor', idx)),
            'source_file':      str(item.get('source_file', '')),
            'mapel':            mapel, 'kelas': kelas,
            'soal':             soal,  'jawaban_guru': jawaban,
            'skor_akhir':       result['cosine_similarity'],
            'skor_pertanyaan':  result['question_similarity'],
            'skor_jawaban':     result['answer_similarity'],
            'status':           result['status'],
            'jawaban_acuan':    result.get('reference_answer', ''),
            'pertanyaan_acuan': result.get('reference_question', ''),
            'materi_relevan':   result.get('relevant_material', ''),
            'analisis':         result.get('analysis', ''),
            'rekomendasi':      result.get('recommendation', ''),
            'soal_perbaikan':   revision['soal_perbaikan'],
            'kunci_perbaikan':  revision['kunci_perbaikan'],
            'rouge1_f':         r1.get('f', 0.0),
            'top_chunks':       result.get('top_chunks', []),
        })

    if not rows:
        raise ValueError('Tidak ada soal valid yang dapat dievaluasi.')

    return {
        'summary': {
            'total_item':      len(rows),
            'relevan':         sum(1 for r in rows if r['status'] == 'Relevan'),
            'direvisi':        sum(1 for r in rows if r['status'] == 'Direvisi'),
            'tidak_relevan':   sum(1 for r in rows if r['status'] == 'Tidak Relevan'),
            'rata_rata_skor':  float(np.mean([r['skor_akhir'] for r in rows])),
            'pendekatan':      pendekatan,
        },
        'items':  rows,
        'models': {'sbert': SBERT_MODEL, 'mt5': MT5_MODEL},
        'input_limits': {
            'max_soal_chars':     MAX_SOAL_CHARS,
            'max_jawaban_chars':  MAX_JAWABAN_CHARS,
            'max_files':          MAX_FILES,
            'max_items_per_file': MAX_ITEMS_PER_FILE,
        },
    }
