from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd


# Kandidat nama kolom — urutan = prioritas
QUESTION_CANDIDATES  = ["pertanyaan", "question", "soal", "q", "butir soal"]
ANSWER_CANDIDATES    = ["jawaban", "answer_text", "answer", "kunci jawaban", "a"]
CONTEXT_CANDIDATES   = ["context", "context diagram", "sumber", "ctx", "text"]
REFERENCE_CANDIDATES = ["referensi", "unnamed: 4", "source", "reference"]


# Mencari nama kolom yang cocok dari beberapa kemungkinan nama.
# Contoh: kalau dataset punya kolom "question", sistem tetap tahu itu kolom soal.
def _pick_column(columns: Iterable[str], candidates: list[str]) -> str | None:
    lowered = {str(col).strip().lower(): col for col in columns}
    for candidate in candidates:
        match = lowered.get(candidate.strip().lower())
        if match is not None:
            return str(match)
    return None


# Mengambil angka kelas dari nama sheet Excel.
# Contoh: sheet "Kelas 4" akan dibaca sebagai kelas 4.
def _infer_kelas(sheet_name: str) -> int | None:
    digits = ''.join(ch for ch in str(sheet_name) if ch.isdigit())
    return int(digits) if digits else None


# Memuat dataset soal-jawaban dari file Excel IPA, IPS, dan PPKN.
# Output-nya disatukan menjadi satu DataFrame agar evaluator mudah mencari acuan.
def load_qa_spreadsheets(data_dir: str | Path) -> pd.DataFrame:
    """
    Memuat IPA, IPS, dan PPKN menjadi satu tabel seragam.
    Menangani variasi nama kolom di tiap file dataset.
    """
    data_dir = Path(data_dir)
    file_specs = [
        (data_dir / 'IPA KELAS 4-6.xlsx', 'IPA'),
        (data_dir / 'IPS.xlsx',            'IPS'),
        (data_dir / 'PPKN.xlsx',           'PKN'),
    ]
    rows: list[pd.DataFrame] = []

    for file_path, mapel in file_specs:
        if not file_path.exists():
            raise FileNotFoundError(f'File dataset tidak ditemukan: {file_path}')

        workbook = pd.ExcelFile(file_path)
        for sheet_name in workbook.sheet_names:
            if str(sheet_name).strip().lower() in {'all', 'source'}:
                continue

            kelas = _infer_kelas(sheet_name)
            if kelas is None:
                continue

            df = pd.read_excel(file_path, sheet_name=sheet_name)
            if df.empty:
                continue

            # nyari kolom dengan case-insensitive matching
            q_col = _pick_column(df.columns, QUESTION_CANDIDATES)
            a_col = _pick_column(df.columns, ANSWER_CANDIDATES)
            c_col = _pick_column(df.columns, CONTEXT_CANDIDATES)
            r_col = _pick_column(df.columns, REFERENCE_CANDIDATES)

            if not all([q_col, a_col, c_col]):
                # Debug: catat kolom yang tidak ditemukan
                missing = []
                if not q_col: missing.append('question')
                if not a_col: missing.append('answer')
                if not c_col: missing.append('context')
                print(f"  [SKIP] {file_path.name} sheet '{sheet_name}': "
                      f"kolom tidak ditemukan: {missing}. "
                      f"Kolom tersedia: {list(df.columns)}")
                continue

            clean = pd.DataFrame({
                'mapel':     mapel,
                'kelas':     kelas,
                'pertanyaan': df[q_col].fillna('').astype(str).str.strip(),
                'jawaban':   df[a_col].fillna('').astype(str).str.strip(),
                'context':   df[c_col].fillna('').astype(str).str.strip(),
                'referensi': df[r_col].fillna('').astype(str).str.strip() if r_col else '',
                'sheet':     str(sheet_name),
                'sumber_file': file_path.name,
            })
            clean = clean[(clean['pertanyaan'] != '') & (clean['context'] != '')]
            if not clean.empty:
                rows.append(clean)
                print(f"  [OK] {file_path.name} sheet '{sheet_name}': "
                      f"{len(clean)} baris (q={q_col}, a={a_col}, c={c_col})")

    if not rows:
        raise ValueError('Tidak ada data spreadsheet yang berhasil dimuat.')

    merged = pd.concat(rows, ignore_index=True)
    merged['search_text'] = (
        merged['pertanyaan'].fillna('') + ' ' +
        merged['context'].fillna('')
    ).str.strip()

    print(f"\n[DATA LOADER] Total: {len(merged)} baris")
    print(merged.groupby(['mapel','kelas']).size().to_string())
    return merged


# Memuat korpus materi referensi dari file CSV hasil ekstraksi buku.
# Data ini menjadi sumber konteks/materi pendukung untuk evaluasi soal.
def load_reference_corpus(data_dir: str | Path) -> pd.DataFrame:
    data_dir = Path(data_dir)
    file_paths = [
        data_dir / 'data_bersih.csv',
        data_dir / 'data_bersih_tambahan_final.csv',
    ]
    required = {'doc_path', 'mapel', 'kelas', 'text'}
    frames: list[pd.DataFrame] = []

    for file_path in file_paths:
        if not file_path.exists():
            continue
        df = pd.read_csv(file_path)
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f'Kolom wajib pada {file_path.name} tidak lengkap: {missing}')
        clean = df[list(required)].fillna('').copy()
        clean['doc_path'] = clean['doc_path'].astype(str).str.strip()
        clean['mapel'] = clean['mapel'].astype(str).str.strip()
        clean['text'] = clean['text'].astype(str).str.strip()
        clean['kelas'] = pd.to_numeric(clean['kelas'], errors='coerce')
        clean = clean.dropna(subset=['kelas'])
        clean['kelas'] = clean['kelas'].astype(int)
        clean = clean[(clean['text'] != '') & (clean['mapel'] != '')]
        if not clean.empty:
            frames.append(clean)

    if not frames:
        return pd.DataFrame(columns=['doc_path', 'mapel', 'kelas', 'text'])

    merged = pd.concat(frames, ignore_index=True).drop_duplicates()
    return merged.fillna('')
