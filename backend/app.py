"""
app.py — Automated Item Reviewer (Program Gabungan)
====================================================
Endpoint:
  GET  /                    → Halaman utama (frontend HTML)
  GET  /health              → Status sistem + info batas input
  POST /api/evaluate        → Evaluasi satu soal (pilih pendekatan)
  POST /api/evaluate-both   → Evaluasi dengan KEDUA pendekatan sekaligus
  POST /api/evaluate-files  → Upload file soal guru (maks 5 file)
  GET  /api/limits          → Info batas input (untuk frontend)
"""
from __future__ import annotations
from pathlib import Path
import csv
import io
from tempfile import NamedTemporaryFile

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from .evaluator import (
    MAX_FILES, MAX_ITEMS_PER_FILE, MAX_JAWABAN_CHARS, MAX_SOAL_CHARS,
    evaluate_both, evaluate_item, evaluate_uploaded_items, load_artifacts,
)
from .model_evaluation import compare_model_approaches, evaluate_model_with_rouge
from .upload_parser import parse_uploaded_items

BASE_DIR     = Path(__file__).resolve().parent.parent
DATA_DIR     = BASE_DIR / 'data'
FRONTEND_DIR = BASE_DIR / 'frontend'

app = FastAPI(
    title='Automated Item Reviewer — Program Gabungan',
    description='Sistem Evaluasi Soal SD — SBERT+mT5 & mT5 Langsung',
    version='2.0.0',
)
app.add_middleware(
    CORSMiddleware, allow_origins=['*'],
    allow_credentials=True, allow_methods=['*'], allow_headers=['*'],
)
app.mount('/frontend', StaticFiles(directory=str(FRONTEND_DIR)), name='frontend')


# ─── Request Models ───────────────────────────────────────────────────────────
class EvalRequest(BaseModel):
    # Struktur request untuk evaluasi satu soal dari frontend.
    # FastAPI mengecek mapel, kelas, soal, jawaban, dan pendekatan sebelum
    # datanya dikirim ke fungsi evaluator.
    mapel:      str = Field(..., examples=['PKN', 'IPS', 'IPA'])
    kelas:      int = Field(..., ge=1, le=6)
    soal:       str = Field(..., min_length=5, max_length=MAX_SOAL_CHARS)
    jawaban:    str = Field(..., min_length=1, max_length=MAX_JAWABAN_CHARS)
    pendekatan: str = Field(default='sbert_mt5',
                            pattern='^(sbert_mt5|mt5_langsung)$')

    @field_validator('soal')
    @classmethod
    def soal_not_empty(cls, v: str) -> str:
        # Validasi agar soal tidak hanya berisi spasi.
        if not v.strip():
            raise ValueError('Butir soal tidak boleh hanya spasi.')
        return v.strip()

    @field_validator('jawaban')
    @classmethod
    def jawaban_not_empty(cls, v: str) -> str:
        # Validasi agar jawaban tidak hanya berisi spasi.
        if not v.strip():
            raise ValueError('Kunci jawaban tidak boleh hanya spasi.')
        return v.strip()


class BothRequest(BaseModel):
    # Struktur request untuk membandingkan Pendekatan 1 dan Pendekatan 2.
    mapel:   str = Field(..., examples=['PKN', 'IPS', 'IPA'])
    kelas:   int = Field(..., ge=1, le=6)
    soal:    str = Field(..., min_length=5, max_length=MAX_SOAL_CHARS)
    jawaban: str = Field(..., min_length=1, max_length=MAX_JAWABAN_CHARS)




class HistoryExportRequest(BaseModel):
    # Struktur request untuk export riwayat evaluasi ke CSV, XLSX, atau PDF.
    items: list[dict] = Field(default_factory=list)
    format: str = Field(default='csv', pattern='^(csv|xlsx|pdf)$')


class ModelEvalRequest(BaseModel):
    # Struktur request untuk evaluasi model menggunakan dataset uji.
    eval_file: str = Field(..., examples=['data/model_eval_sample.csv'])
    pendekatan: str = Field(default='sbert_mt5', pattern='^(sbert_mt5|mt5_langsung)$')
    top_k: int = Field(default=3, ge=1, le=10)


class ModelCompareRequest(BaseModel):
    # Struktur request untuk membandingkan evaluasi dataset dengan dua pendekatan.
    eval_file: str = Field(..., examples=['data/model_eval_sample.csv'])
    top_k: int = Field(default=3, ge=1, le=10)


def _history_rows(items: list[dict]) -> tuple[list[str], list[list[str]]]:
    # Mengubah riwayat dari frontend menjadi format tabel.
    # Output fungsi ini dipakai oleh pembuat CSV, XLSX, dan PDF.
    headers = [
        'No','Soal','Jawaban','Skor Akhir','Status','Mapel','Pendekatan','Waktu',
        'Analisis','Rekomendasi','ROUGE1_F','ROUGE1_Recall','ROUGE1_Precision',
        'Chunk1_Teks','Chunk1_Skor','Chunk1_Jawaban_Acuan','Chunk1_Referensi_Buku',
        'Chunk2_Teks','Chunk2_Skor','Chunk2_Jawaban_Acuan','Chunk2_Referensi_Buku',
        'Chunk3_Teks','Chunk3_Skor','Chunk3_Jawaban_Acuan','Chunk3_Referensi_Buku',
    ]
    rows = []
    for i, h in enumerate(items, 1):
        ch = h.get('chunks', []) or []
        c1, c2, c3 = (ch+[{}, {}, {}])[:3]
        r1 = h.get('rouge1', {}) or {}
        rows.append([
            str(i),
            str(h.get('soal', '')),
            str(h.get('jawaban', '')),
            f"{float(h.get('score', 0) or 0):.4f}",
            str(h.get('status', '')),
            str(h.get('mapel', '')),
            str(h.get('pend', '')),
            str(h.get('time', '')),
            str(h.get('analysis', '')),
            str(h.get('recommendation', '')),
            f"{float(r1.get('f', 0) or 0):.4f}",
            f"{float(r1.get('recall', 0) or 0):.4f}",
            f"{float(r1.get('precision', 0) or 0):.4f}",
            str(c1.get('text', '')), f"{float(c1.get('score', 0) or 0):.4f}", str(c1.get('answer', '')), str(c1.get('reference', '')),
            str(c2.get('text', '')), f"{float(c2.get('score', 0) or 0):.4f}", str(c2.get('answer', '')), str(c2.get('reference', '')),
            str(c3.get('text', '')), f"{float(c3.get('score', 0) or 0):.4f}", str(c3.get('answer', '')), str(c3.get('reference', '')),
        ])
    return headers, rows


def _make_csv(headers: list[str], rows: list[list[str]]) -> bytes:
    # Membuat file CSV dari data riwayat evaluasi.
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    return ('﻿' + buf.getvalue()).encode('utf-8')


def _make_xlsx(headers: list[str], rows: list[list[str]]) -> bytes:
    # Membuat file Excel dari data riwayat evaluasi.
    wb = Workbook()
    ws = wb.active
    ws.title = 'Riwayat Evaluasi'
    ws.append(headers)
    for row in rows:
        ws.append(row)
    for cell in ws[1]:
        cell.font = cell.font.copy(bold=True)
    for col in ws.columns:
        max_len = max(len(str(c.value or '')) for c in col[:100])
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 2, 12), 40)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _wrap_text(c: canvas.Canvas, text: str, font_name: str, font_size: int, max_width: float) -> list[str]:
    # Memecah teks panjang agar tidak keluar dari batas halaman PDF.
    words = (text or '').split()
    if not words:
        return ['-']
    lines, cur = [], words[0]
    for word in words[1:]:
        trial = cur + ' ' + word
        if stringWidth(trial, font_name, font_size) <= max_width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def _make_pdf(headers: list[str], rows: list[list[str]]) -> bytes:
    # Membuat file PDF sederhana untuk riwayat evaluasi.
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    width, height = A4
    margin = 40
    y = height - margin
    c.setTitle('Riwayat Evaluasi')
    c.setFont('Helvetica-Bold', 14)
    c.drawString(margin, y, 'Riwayat Evaluasi Manual')
    y -= 22
    c.setFont('Helvetica', 9)
    c.drawString(margin, y, f'Total data: {len(rows)}')
    y -= 18
    for idx, row in enumerate(rows, 1):
        entry = dict(zip(headers, row))
        blocks = [
            f"{idx}. {entry['Skor Akhir']} - {entry['Status']} | {entry['Mapel']} | {entry['Pendekatan']} | {entry['Waktu']}",
            f"Soal: {entry['Soal']}",
            f"Jawaban: {entry['Jawaban']}",
            f"Analisis: {entry['Analisis'] or '-'}",
            f"Rekomendasi: {entry['Rekomendasi'] or '-'}",
        ]
        needed = 0
        wrapped_blocks = []
        for block in blocks:
            lines = _wrap_text(c, block, 'Helvetica', 9, width - 2*margin)
            wrapped_blocks.append(lines)
            needed += len(lines) * 12 + 4
        if y - needed < margin:
            c.showPage()
            y = height - margin
        for lines in wrapped_blocks:
            for line in lines:
                c.drawString(margin, y, line)
                y -= 12
            y -= 4
        y -= 6
    c.save()
    return out.getvalue()

# ─── Startup ──────────────────────────────────────────────────────────────────
@app.on_event('startup')
def warmup():
    # Memuat dataset dan model saat server mulai agar request pertama lebih siap.
    try:
        load_artifacts(str(DATA_DIR))
    except Exception:
        pass


# ─── Endpoints ────────────────────────────────────────────────────────────────
@app.get('/health')
def health():
    # Endpoint untuk mengecek server backend berjalan.
    return {
        'status':  'ok',
        'version': '2.0.0',
        'program': 'Automated Item Reviewer — Program Gabungan',
        'batas_input': {
            'max_soal_karakter':    MAX_SOAL_CHARS,
            'max_jawaban_karakter': MAX_JAWABAN_CHARS,
            'max_file_upload':      MAX_FILES,
            'max_soal_per_file':    MAX_ITEMS_PER_FILE,
        },
    }


@app.get('/api/limits')
def get_limits():
    """Info batas input — digunakan frontend untuk counter karakter."""
    return {
        'max_soal_chars':      MAX_SOAL_CHARS,
        'max_jawaban_chars':   MAX_JAWABAN_CHARS,
        'max_files':           MAX_FILES,
        'max_items_per_file':  MAX_ITEMS_PER_FILE,
    }


@app.get('/')
def home():
    # Mengirim file index.html sebagai halaman utama aplikasi.
    return FileResponse(FRONTEND_DIR / 'index.html')



@app.get('/api/data-info')
def data_info():
    """Info kelas yang tersedia per mata pelajaran."""
    try:
        art = load_artifacts(str(DATA_DIR))
        df = art.qa_df
        info = {}
        for mapel in df['mapel'].unique():
            kelas_list = sorted(df[df['mapel']==mapel]['kelas'].unique().tolist())
            info[mapel] = kelas_list
        return {'tersedia': info,
                'catatan': 'Frontend tetap menampilkan semua pilihan kelas. Jika data acuan suatu kelas belum ada, sistem akan memberi peringatan dan memakai kelas terdekat.'}
    except Exception as e:
        return {'error': str(e)}

@app.post('/api/evaluate')
def api_evaluate(payload: EvalRequest):
    """
    Evaluasi satu soal dengan pendekatan yang dipilih.
    Pilih: sbert_mt5 atau mt5_langsung
    """
    # Alur untuk uji program:
    # frontend memanggil endpoint ini, lalu endpoint ini memanggil `evaluate_item`
    # di evaluator.py. Dari sana sistem memilih pipeline SBERT+mT5 atau mT5 langsung.
    try:
        return evaluate_item(
            data_dir=str(DATA_DIR),
            mapel=payload.mapel,
            kelas=payload.kelas,
            soal=payload.soal,
            jawaban=payload.jawaban,
            pendekatan=payload.pendekatan,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/api/evaluate-both')
def api_evaluate_both(payload: BothRequest):
    """
    Jalankan KEDUA pendekatan sekaligus untuk perbandingan.
    Berguna untuk demo ke penguji.
    """
    # Output endpoint ini memperlihatkan perbedaan skor, status, dan ROUGE
    # antara pendekatan SBERT+mT5 dan mT5 langsung.
    try:
        return evaluate_both(
            data_dir=str(DATA_DIR),
            mapel=payload.mapel,
            kelas=payload.kelas,
            soal=payload.soal,
            jawaban=payload.jawaban,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/api/evaluate-model')
def api_evaluate_model(payload: ModelEvalRequest):
    """
    Evaluasi model pada sekumpulan data uji.
    Dataset uji minimal berisi kolom:
    mapel, kelas, soal, jawaban, rekomendasi_acuan
    """
    # Endpoint ini dipakai ketika ingin menguji performa program dengan file
    # dataset, bukan hanya satu input manual dari frontend.
    try:
        eval_path = Path(payload.eval_file)
        if not eval_path.is_absolute():
            eval_path = BASE_DIR / eval_path

        return evaluate_model_with_rouge(
            data_dir=str(DATA_DIR),
            eval_file=str(eval_path),
            pendekatan=payload.pendekatan,
            top_k=payload.top_k,
        )
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/api/compare-model-approaches')
def api_compare_model_approaches(payload: ModelCompareRequest):
    """
    Bandingkan evaluasi dataset antara SBERT+mT5 dan mT5 langsung.
    Output berisi hasil lengkap masing-masing pendekatan dan ringkasan
    perbandingan ROUGE, accuracy, dan macro F1.
    """
    try:
        eval_path = Path(payload.eval_file)
        if not eval_path.is_absolute():
            eval_path = BASE_DIR / eval_path

        return compare_model_approaches(
            data_dir=str(DATA_DIR),
            eval_file=str(eval_path),
            top_k=payload.top_k,
        )
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post('/api/evaluate-files')
async def api_evaluate_files(
    files:      list[UploadFile] = File(...),
    mapel:      str = Form(...),
    kelas:      int = Form(...),
    pendekatan: str = Form(default='sbert_mt5'),
):
    """
    Evaluasi batch file soal guru.
    Batas: maks 5 file, tiap file maks 500 soal.
    Format: PDF, XLSX, XLS, CSV, TXT, MD
    """
    # Alurnya: file dibaca -> parse_uploaded_items() -> evaluate_uploaded_items().
    if len(files) > MAX_FILES:
        raise HTTPException(
            status_code=400,
            detail=f'Maksimal {MAX_FILES} file per upload. '
                   f'Kamu mengirim {len(files)} file.',
        )

    all_items, processed, skipped = [], [], []

    for f in files:
        fname = f.filename or 'upload'
        data  = await f.read()
        if not data:
            skipped.append({'file': fname, 'reason': 'File kosong.'}); continue
        try:
            items = parse_uploaded_items(fname, data, mapel, kelas)
            # Batasi per file
            if len(items) > MAX_ITEMS_PER_FILE:
                items = items[:MAX_ITEMS_PER_FILE]
                skipped.append({
                    'file': fname,
                    'reason': f'Hanya {MAX_ITEMS_PER_FILE} soal pertama yang diproses '
                              f'(file memiliki lebih dari {MAX_ITEMS_PER_FILE} soal).',
                })
            for item in items:
                item['source_file'] = fname
            all_items.extend(items)
            processed.append(fname)
        except Exception as e:
            skipped.append({'file': fname, 'reason': str(e)})

    if not all_items:
        if skipped:
            detail = 'Semua file gagal diproses:\n' + '\n'.join(
                f"• {s['file']}: {s['reason']}" for s in skipped)
        else:
            detail = 'Tidak ada soal valid ditemukan.'
        raise HTTPException(status_code=400, detail=detail)

    result = evaluate_uploaded_items(
        data_dir=str(DATA_DIR),
        items=all_items,
        pendekatan=pendekatan,
    )
    result.update({
        'uploaded_files': processed,
        'skipped_files':  skipped,
        'file_count':     len(processed),
    })
    return result


@app.post('/api/export-history')
def export_history(payload: HistoryExportRequest):
    # Mengunduh riwayat evaluasi yang dipilih user ke format CSV, XLSX, atau PDF.
    if not payload.items:
        raise HTTPException(status_code=400, detail='Tidak ada riwayat yang dipilih.')
    headers, rows = _history_rows(payload.items)
    fmt = payload.format
    if fmt == 'csv':
        data = _make_csv(headers, rows)
        media = 'text/csv; charset=utf-8'
        suffix = '.csv'
    elif fmt == 'xlsx':
        data = _make_xlsx(headers, rows)
        media = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        suffix = '.xlsx'
    else:
        data = _make_pdf(headers, rows)
        media = 'application/pdf'
        suffix = '.pdf'

    tmp = NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(data)
    tmp.close()
    return FileResponse(tmp.name, media_type=media, filename=f'riwayat_terpilih{suffix}')
