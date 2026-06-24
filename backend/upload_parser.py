"""upload_parser.py — Parser file soal guru (Excel, CSV, TXT, PDF)"""
from __future__ import annotations
import io, re
from collections import defaultdict
from typing import Iterable
import pandas as pd

try:
    from pypdf import PdfReader
except Exception:
    PdfReader = None

try:
    import pdfplumber
except Exception:
    pdfplumber = None

QUESTION_CANDIDATES = ['soal','pertanyaan','question','butir soal','butir_soal','teks soal','item','q']
ANSWER_CANDIDATES   = ['jawaban','kunci jawaban','kunci_jawaban','answer','answer_text','kunci','a']
MAPEL_CANDIDATES    = ['mapel','mata pelajaran','mata_pelajaran','subject','pelajaran']
KELAS_CANDIDATES    = ['kelas','grade','tingkat']

_PG = re.compile(r'^[A-Ea-e][\.\)]?$')
_HEADER_RE = re.compile(r'^(Bab\s+\d+|Soal\s+Latihan|Evaluasi|Kisi|Petunjuk)', re.I)
_Q_RE = re.compile(r'^(\d+)[.)\s]+(.+)$')
_A_RE = re.compile(r'^(?:jawaban|kunci(?:\s+jawaban)?|kj|answer|answer\s*text)\s*[:;=]\s*(.+)$', re.I)
_OPT_RE = re.compile(r'^([A-Ea-e])[\.\)]\s+(.+)$')
_CAMEL_SPLIT_RE = re.compile(r'^(.*?[a-z])([A-Z].*)$')


# Mengecek apakah jawaban hanya berupa huruf pilihan ganda seperti A/B/C/D.
# Program butuh jawaban teks lengkap, jadi jawaban seperti ini biasanya dilewati.
def _is_pg(j: str) -> bool:
    return bool(_PG.match(j.strip()))


# Membersihkan teks dari karakter kosong dan merapikan spasi.
def _clean(t: str) -> str:
    t = str(t or '').replace('\x00',' ')
    return re.sub(r'\s+',' ', t, flags=re.UNICODE).strip()


# Mencari nama kolom yang sesuai dari beberapa kandidat nama kolom.
# Contoh: "soal", "pertanyaan", dan "question" dianggap sebagai kolom soal.
def _pick(cols: Iterable[str], cands: list[str]) -> str | None:
    low = {str(c).strip().lower(): c for c in cols}
    for cand in cands:
        h = low.get(cand.lower())
        if h:
            return str(h)
    return None


# Mengubah DataFrame Excel/CSV menjadi list item soal.
# Fungsi ini membaca kolom soal, jawaban, mapel, dan kelas.
def _from_df(df: pd.DataFrame, dm: str, dk: int) -> list[dict]:
    qc = _pick(df.columns, QUESTION_CANDIDATES)
    ac = _pick(df.columns, ANSWER_CANDIDATES)
    mc = _pick(df.columns, MAPEL_CANDIDATES)
    kc = _pick(df.columns, KELAS_CANDIDATES)
    if not qc:
        raise ValueError(
            f'Kolom SOAL tidak ditemukan. Kolom di file: {list(df.columns)}.\n'
            f'Nama kolom yang diterima: soal, pertanyaan, question.')
    if not ac:
        raise ValueError(
            f'Kolom JAWABAN tidak ditemukan. Kolom di file: {list(df.columns)}.\n'
            f'Nama kolom yang diterima: jawaban, kunci jawaban, answer.')
    items, pg = [], 0
    for _, row in df.iterrows():
        s = _clean(row.get(qc,''))
        j = _clean(row.get(ac,''))
        if not s or not j:
            continue
        if _is_pg(j):
            pg += 1
            continue
        try:
            k = int(str(row.get(kc, dk)).strip())
        except Exception:
            k = int(dk)
        items.append({
            'nomor': len(items) + 1,
            'soal': s,
            'jawaban': j,
            'mapel': _clean(row.get(mc, dm)) if mc else dm,
            'kelas': k
        })
    if not items:
        if pg:
            raise ValueError(
                f'{pg} baris dilewati karena jawaban berupa huruf pilihan ganda (A/B/C/D).\n'
                f'Sistem butuh jawaban TEKS lengkap.\n'
                f'Contoh: kolom jawaban isi "gotong royong" bukan "A".')
        raise ValueError('Tidak ada baris soal+jawaban valid ditemukan di file.')
    return items


# Membaca file TXT/MD dengan format "Soal: ..." dan "Jawaban: ...".
# Output-nya dibuat sama seperti hasil parser Excel/CSV.
def _from_txt(text: str, dm: str, dk: int) -> list[dict]:
    text = text.replace('\r\n','\n').replace('\r','\n')
    pat = re.compile(
        r'(?:^|\n)\s*(?:nomor\s*:?\s*(\d+)\s*\n)?\s*(?:soal|pertanyaan|question)\s*:\s*(.+?)\n+'
        r'\s*(?:jawaban|kunci(?:\s+jawaban)?|answer|answer\s*text)\s*:\s*(.+?)'
        r'(?=(?:\n\s*(?:nomor\s*:?\s*\d+\s*\n)?\s*(?:soal|pertanyaan|question)\s*:)|\Z)',
        re.IGNORECASE|re.DOTALL)
    matches = list(pat.finditer(text))
    if not matches:
        raise ValueError(
            'Format TXT tidak dikenali.\nGunakan salah satu format berikut:\n'
            'Soal: [teks soal]\nJawaban: [teks jawaban]\n\n'
            'atau\n'
            'Question: [question text]\nAnswer: [answer text]')
    items = []
    for i, m in enumerate(matches, 1):
        s = _clean(m.group(2))
        j = _clean(m.group(3))
        nomor = int(m.group(1)) if m.group(1) else i
        if s and j and not _is_pg(j):
            items.append({'nomor': nomor, 'soal': s, 'jawaban': j, 'mapel': dm, 'kelas': int(dk)})
    if not items:
        raise ValueError('Tidak ada pasangan soal-jawaban valid di file teks.')
    return items


# Mengekstrak teks dari file PDF memakai pypdf.
# Jika PDF berupa scan/gambar, biasanya teks yang terbaca kosong.
def _pdf_text(fb: bytes) -> str:
    if not PdfReader:
        raise RuntimeError('Library pypdf tidak tersedia. Jalankan: pip install pypdf')
    reader = PdfReader(io.BytesIO(fb))
    pages = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or '')
        except Exception:
            pages.append('')
    text = '\n'.join(pages)
    for a, b in [('\u2013','-'),('\u2014','-'),('\u00ad',''),('\u2019',"'"),('\u201c','"'),('\u201d','"')]:
        text = text.replace(a, b)
    return text


# Mengelompokkan posisi teks PDF yang berdekatan.
# Dipakai untuk membaca PDF tabel dua kolom berdasarkan posisi visual teks.
def _cluster_values(values: list[float], tol: float = 2.2) -> list[float]:
    values = sorted(values)
    groups: list[list[float]] = []
    for v in values:
        if not groups or v - groups[-1][-1] > tol:
            groups.append([v])
        else:
            groups[-1].append(v)
    return [sum(g) / len(g) for g in groups]


# Mencari grup posisi PDF yang paling dekat dengan posisi teks tertentu.
def _nearest_group(value: float, groups: list[float]) -> float:
    return min(groups, key=lambda g: abs(value - g))


# Menggabungkan kata-kata PDF menjadi satu baris teks berdasarkan urutan kiri ke kanan.
def _join_words(words: list[dict]) -> str:
    return _clean(' '.join(w['text'] for w in sorted(words, key=lambda x: x['x0'])))


# Membagi kata PDF menjadi kolom kiri dan kanan berdasarkan posisi X.
# Dipakai untuk membaca format tabel dua kolom.
def _split_words_by_x(words: list[dict], split_x: float) -> tuple[str, str]:
    left: list[str] = []
    right: list[str] = []
    for w in sorted(words, key=lambda x: x['x0']):
        text = w['text']
        x0, x1 = float(w['x0']), float(w['x1'])
        if x1 <= split_x:
            left.append(text)
        elif x0 >= split_x:
            right.append(text)
        else:
            m = _CAMEL_SPLIT_RE.match(text)
            if m:
                left.append(m.group(1))
                right.append(m.group(2))
            else:
                if (x0 + x1) / 2 <= split_x:
                    left.append(text)
                else:
                    right.append(text)
    return _clean(' '.join(left)), _clean(' '.join(right))


# Parser khusus PDF yang bentuknya tabel dua kolom.
# Fungsi ini mencoba mencocokkan halaman pertanyaan dengan halaman jawaban.
def _from_pdf_two_column_table(file_bytes: bytes, dm: str, dk: int) -> list[dict]:
    if not pdfplumber:
        raise ValueError('Library pdfplumber belum tersedia untuk membaca PDF tabel dua kolom.')

    questions: list[tuple[int, str, str]] = []
    answers: list[tuple[str, str]] = []

    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            words = page.extract_words(use_text_flow=False) or []
            if not words:
                continue

            first_text = ' '.join(w['text'] for w in words[:15]).lower()
            nums = sum(1 for w in words if w['text'].isdigit() and float(w['x0']) < 130)
            mapel_hits = sum(1 for w in words if w['text'].upper() == dm.upper() and 170 <= float(w['x0']) <= 230)
            left_count = sum(1 for w in words if float(w['x0']) < 180)
            right_count = sum(1 for w in words if float(w['x0']) > 230)

            mode = None
            if nums >= 10 and mapel_hits >= 10:
                mode = 'question'
            elif nums < 10 and left_count > 100 and right_count > 100 and 'referensi' not in first_text:
                mode = 'answer'

            if not mode:
                continue

            tops = _cluster_values([round(float(w['top']), 1) for w in words], tol=2.2)
            lines: dict[float, list[dict]] = defaultdict(list)
            for w in words:
                lines[_nearest_group(round(float(w['top']), 1), tops)].append(w)

            if mode == 'question':
                for top in sorted(lines):
                    ws = lines[top]
                    nomor = _clean(' '.join(w['text'] for w in ws if float(w['x0']) < 130))
                    mapel = _clean(' '.join(w['text'] for w in ws if 170 <= float(w['x0']) < 250))
                    soal = _clean(' '.join(
                        w['text'] for w in sorted(ws, key=lambda x: x['x0']) if float(w['x0']) >= 280
                    ))
                    if nomor.isdigit() and soal:
                        questions.append((int(nomor), mapel or dm, soal))
            else:
                raw_rows: list[tuple[float, str, str]] = []
                for top in sorted(lines):
                    ws = lines[top]
                    row_text = _join_words(ws)
                    if row_text.lower() == 'jawaban context':
                        continue
                    left_text, right_text = _split_words_by_x(ws, split_x=236.5)
                    if left_text or right_text:
                        raw_rows.append((top, left_text, right_text))

                i = 0
                while i < len(raw_rows):
                    top, left_text, right_text = raw_rows[i]
                    if i + 1 < len(raw_rows) and abs(raw_rows[i + 1][0] - top) <= 2.2:
                        _, next_left, next_right = raw_rows[i + 1]
                        if not left_text and right_text and next_left and not next_right:
                            left_text = next_left
                            i += 1
                        elif left_text and not right_text and not next_left and next_right:
                            right_text = next_right
                            i += 1
                    if left_text:
                        answers.append((left_text, right_text))
                    i += 1

    if questions and answers and len(questions) == len(answers):
        items = []
        for (nomor, mapel, soal), (jawaban, _context) in zip(questions, answers):
            if soal and jawaban and not _is_pg(jawaban):
                items.append({
                    'nomor': nomor,
                    'soal': soal,
                    'jawaban': jawaban,
                    'mapel': mapel or dm,
                    'kelas': int(dk),
                })
        if items:
            return items

    raise ValueError(
        'PDF tabel terdeteksi, tetapi jumlah pertanyaan dan jawaban tidak cocok. '
        f'Pertanyaan={len(questions)}, jawaban={len(answers)}.'
    )


# Menyelesaikan satu item hasil parsing PDF.
# Jika jawaban masih huruf pilihan ganda, fungsi ini mencoba mengganti dengan teks opsi.
def _finalize_pdf_item(items: list[dict], dm: str, dk: int,
                       cur_no: int | None, cur_q: list[str],
                       options: dict[str, str], answer_raw: str | None) -> bool:
    soal = _clean(' '.join(cur_q))
    jawaban = _clean(answer_raw or '')
    if not soal or not jawaban:
        return False

    if _is_pg(jawaban):
        letter = jawaban[0].upper()
        mapped = _clean(options.get(letter, ''))
        if mapped:
            jawaban = mapped
        else:
            return False

    if len(jawaban) <= 2:
        return False

    items.append({
        'nomor': cur_no or len(items) + 1,
        'soal': soal,
        'jawaban': jawaban,
        'mapel': dm,
        'kelas': int(dk),
    })
    return True


# Membaca isi PDF biasa menjadi daftar soal-jawaban.
# Fungsi ini mendukung format bernomor, pilihan ganda dengan opsi, dan fallback ke parser TXT.
def _from_pdf(text: str, dm: str, dk: int, file_bytes: bytes | None = None) -> list[dict]:
    if not text or not text.strip():
        raise ValueError(
            'PDF tidak dapat dibaca karena teksnya kosong.\n\n'
            'Kemungkinan file berupa hasil scan/gambar.\n'
            'Parser saat ini belum memakai OCR.\n\n'
            'Solusi: ubah ke Excel/CSV, atau gunakan PDF teks yang bisa diseleksi.'
        )

    # Deteksi format tabel seperti: halaman pertanyaan + halaman jawaban/context
    table_like_pdf = (
        file_bytes is not None
        and 'Jawaban Context' in text
        and re.search(rf'\b1\s+{re.escape(dm)}\b', text, re.I) is not None
    )
    if table_like_pdf:
        try:
            return _from_pdf_two_column_table(file_bytes, dm, dk)
        except Exception:
            pass

    lines = [l.strip() for l in text.replace('\r','\n').splitlines() if l.strip()]
    items: list[dict] = []
    cur_no: int | None = None
    cur_q: list[str] = []
    options: dict[str, str] = {}
    answer_raw: str | None = None
    unresolved_pg = 0

    def flush():
        nonlocal cur_no, cur_q, options, answer_raw, unresolved_pg
        if cur_q and answer_raw:
            ok = _finalize_pdf_item(items, dm, dk, cur_no, cur_q, options, answer_raw)
            if not ok and _is_pg(_clean(answer_raw)):
                unresolved_pg += 1
        cur_no = None
        cur_q = []
        options = {}
        answer_raw = None

    for line in lines:
        if _HEADER_RE.match(line):
            continue

        qm = _Q_RE.match(line)
        am = _A_RE.match(line)
        om = _OPT_RE.match(line)

        if qm:
            flush()
            cur_no = int(qm.group(1))
            cur_q = [qm.group(2).strip()]
            continue

        if om and cur_q:
            key = om.group(1).upper()
            options[key] = _clean(om.group(2))
            continue

        if am and cur_q:
            answer_raw = am.group(1)
            flush()
            continue

        if cur_q:
            if options:
                last_key = sorted(options.keys())[-1]
                options[last_key] = _clean(options[last_key] + ' ' + line)
            else:
                cur_q.append(line)

    flush()

    seen, result = set(), []
    for it in items:
        key = (it['soal'][:80], it['jawaban'][:60])
        if key not in seen:
            seen.add(key)
            result.append(it)
    if result:
        return result

    try:
        return _from_txt(text, dm, dk)
    except Exception:
        pass

    extra = ''
    if unresolved_pg:
        extra = (
            f'\n• Ditemukan {unresolved_pg} jawaban berupa huruf opsi, '
            f'tetapi teks opsi tidak berhasil dipetakan'
        )
    raise ValueError(
        'PDF tidak dapat diparsing.\n\n'
        'Kemungkinan penyebab:\n'
        '• PDF soal pilihan ganda (A/B/C/D) tanpa kunci jawaban TEKS\n'
        '• Tidak ada baris "Jawaban: [teks]", "Kunci: [teks]", atau "Answer: [text]" di PDF\n'
        '• PDF berupa scan/gambar sehingga teks tidak terbaca\n'
        f'{extra}\n\n'
        'Solusi terbaik: gunakan file Excel/CSV dengan kolom "soal" dan "jawaban" teks lengkap.'
    )


# Fungsi utama untuk membaca file upload.
# Berdasarkan ekstensi file, program memilih parser Excel, CSV, TXT/MD, atau PDF.
def parse_uploaded_items(file_name: str, file_bytes: bytes,
                         default_mapel: str, default_kelas: int) -> list[dict]:
    suf = file_name.lower().rsplit('.', 1)[-1] if '.' in file_name else ''
    if suf in {'xlsx', 'xls'}:
        return _from_df(pd.read_excel(io.BytesIO(file_bytes)), default_mapel, int(default_kelas))
    if suf == 'csv':
        for enc in ('utf-8', 'utf-8-sig', 'latin-1', 'cp1252'):
            for sep in (',', ';', '\t'):
                try:
                    df = pd.read_csv(io.BytesIO(file_bytes), encoding=enc, sep=sep)
                    if len(df.columns) >= 2:
                        return _from_df(df, default_mapel, int(default_kelas))
                except Exception:
                    pass
        raise ValueError('CSV tidak bisa dibaca. Pastikan menggunakan koma sebagai separator.')
    if suf in {'txt', 'md'}:
        for enc in ('utf-8', 'utf-8-sig', 'latin-1'):
            try:
                return _from_txt(file_bytes.decode(enc), default_mapel, int(default_kelas))
            except UnicodeDecodeError:
                continue
        raise ValueError('File TXT tidak bisa dibaca (encoding tidak dikenali).')
    if suf == 'pdf':
        return _from_pdf(_pdf_text(file_bytes), default_mapel, int(default_kelas), file_bytes=file_bytes)
    raise ValueError(f'Format ".{suf}" tidak didukung. Gunakan: xlsx, csv, txt, pdf.')
