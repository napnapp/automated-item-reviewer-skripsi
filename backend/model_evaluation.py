from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from .evaluator import evaluate_item, rouge1

STATUS_LABELS = ['Relevan', 'Direvisi', 'Tidak Relevan']
REQUIRED_COLUMNS = ['mapel', 'kelas', 'soal', 'jawaban', 'rekomendasi_acuan']


@dataclass
class ClassificationSummary:
    # Ringkasan metrik klasifikasi untuk evaluasi model.
    # Dipakai jika dataset uji punya kolom `status_acuan`.
    accuracy: float
    macro_precision: float
    macro_recall: float
    macro_f1: float
    total_with_label: int


def _normalize_text(value: Any) -> str:
    # Mengubah nilai apa pun menjadi teks bersih agar aman dibandingkan.
    return str(value or '').strip()


def _normalize_status(value: Any) -> str:
    # Memastikan status hanya salah satu dari label resmi program.
    text = _normalize_text(value)
    if text in STATUS_LABELS:
        return text
    return ''


def _safe_div(num: float, den: float) -> float:
    # Pembagian aman agar program tidak error saat pembaginya nol.
    return num / den if den else 0.0


def _compute_classification_metrics(rows: list[dict[str, Any]]) -> ClassificationSummary:
    # Menghitung accuracy, macro precision, macro recall, dan macro F1.
    # Baris yang dihitung hanya baris yang punya `status_acuan` dan
    # `status_prediksi`, sehingga dataset tanpa label tetap bisa jalan.
    labeled = [
        row for row in rows
        if _normalize_status(row.get('status_acuan')) and _normalize_status(row.get('status_prediksi'))
    ]
    if not labeled:
        return ClassificationSummary(0.0, 0.0, 0.0, 0.0, 0)

    total = len(labeled)
    correct = sum(
        1 for row in labeled
        if _normalize_status(row['status_acuan']) == _normalize_status(row['status_prediksi'])
    )

    precisions: list[float] = []
    recalls: list[float] = []
    f1_scores: list[float] = []

    for label in STATUS_LABELS:
        tp = sum(
            1 for row in labeled
            if _normalize_status(row['status_acuan']) == label
            and _normalize_status(row['status_prediksi']) == label
        )
        fp = sum(
            1 for row in labeled
            if _normalize_status(row['status_acuan']) != label
            and _normalize_status(row['status_prediksi']) == label
        )
        fn = sum(
            1 for row in labeled
            if _normalize_status(row['status_acuan']) == label
            and _normalize_status(row['status_prediksi']) != label
        )

        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * precision * recall, precision + recall)

        precisions.append(precision)
        recalls.append(recall)
        f1_scores.append(f1)

    return ClassificationSummary(
        accuracy=round(_safe_div(correct, total), 4),
        macro_precision=round(sum(precisions) / len(precisions), 4),
        macro_recall=round(sum(recalls) / len(recalls), 4),
        macro_f1=round(sum(f1_scores) / len(f1_scores), 4),
        total_with_label=total,
    )


def load_model_eval_dataset(file_path: str | Path) -> pd.DataFrame:
    """
    Dataset evaluasi model minimal harus berisi:
    mapel, kelas, soal, jawaban, rekomendasi_acuan

    Kolom opsional:
    status_acuan
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f'File evaluasi tidak ditemukan: {file_path}')

    if file_path.suffix.lower() in {'.xlsx', '.xls'}:
        df = pd.read_excel(file_path)
    else:
        df = pd.read_csv(file_path)

    df.columns = [str(col).strip().lower() for col in df.columns]

    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(
            'Kolom dataset evaluasi belum lengkap. '
            f'Kolom wajib: {REQUIRED_COLUMNS}. Kolom yang belum ada: {missing}'
        )

    clean = df.copy()
    for col in ['mapel', 'soal', 'jawaban', 'rekomendasi_acuan', 'status_acuan']:
        if col in clean.columns:
            clean[col] = clean[col].fillna('').astype(str).str.strip()
    clean['kelas'] = clean['kelas'].fillna(0).astype(int)
    clean = clean[
        (clean['mapel'] != '') &
        (clean['kelas'] > 0) &
        (clean['soal'] != '') &
        (clean['jawaban'] != '') &
        (clean['rekomendasi_acuan'] != '')
    ].reset_index(drop=True)

    if clean.empty:
        raise ValueError('Tidak ada baris valid pada dataset evaluasi model.')
    return clean


def evaluate_model_with_rouge(
    data_dir: str | Path,
    eval_file: str | Path,
    pendekatan: str = 'sbert_mt5',
    top_k: int = 3,
) -> dict[str, Any]:
    """
    Jalankan evaluasi model ke banyak data uji, lalu hitung ROUGE terhadap
    rekomendasi acuan. Jika ada kolom status_acuan, fungsi juga menghitung
    accuracy, macro precision, macro recall, dan macro F1.
    """
    # Catatan jaga-jaga untuk uji program:
    # Fungsi ini tidak memanggil model langsung, tetapi memanggil `evaluate_item`
    # dari evaluator.py. Di dalam `evaluate_item`, sistem baru memilih pipeline
    # `sbert_mt5` atau `mt5_langsung`.
    df = load_model_eval_dataset(eval_file)
    rows: list[dict[str, Any]] = []

    for idx, item in df.iterrows():
        result = evaluate_item(
            data_dir=str(data_dir),
            mapel=str(item['mapel']),
            kelas=int(item['kelas']),
            soal=str(item['soal']),
            jawaban=str(item['jawaban']),
            pendekatan=pendekatan,
            top_k=top_k,
        )

        if result.get('multi_result'):
            raise ValueError(
                'Dataset evaluasi model harus berisi satu soal dan satu jawaban per baris.'
            )

        pred_recommendation = _normalize_text(result.get('recommendation'))
        gold_recommendation = _normalize_text(item.get('rekomendasi_acuan'))
        rouge = rouge1(pred_recommendation, gold_recommendation)

        rows.append({
            'nomor': idx + 1,
            'mapel': str(item['mapel']),
            'kelas': int(item['kelas']),
            'soal': str(item['soal']),
            'jawaban': str(item['jawaban']),
            'status_prediksi': _normalize_text(result.get('status')),
            'status_acuan': _normalize_text(item.get('status_acuan', '')),
            'rekomendasi_prediksi': pred_recommendation,
            'rekomendasi_acuan': gold_recommendation,
            'rouge1_recall': float(rouge['recall']),
            'rouge1_precision': float(rouge['precision']),
            'rouge1_f': float(rouge['f']),
            'skor_akhir': float(result.get('cosine_similarity', 0.0) or 0.0),
            'pendekatan': pendekatan,
        })

    rouge_recall_avg = round(sum(row['rouge1_recall'] for row in rows) / len(rows), 4)
    rouge_precision_avg = round(sum(row['rouge1_precision'] for row in rows) / len(rows), 4)
    rouge_f_avg = round(sum(row['rouge1_f'] for row in rows) / len(rows), 4)
    cls = _compute_classification_metrics(rows)

    return {
        'summary': {
            'total_data_uji': len(rows),
            'pendekatan': pendekatan,
            'avg_rouge1_recall': rouge_recall_avg,
            'avg_rouge1_precision': rouge_precision_avg,
            'avg_rouge1_f': rouge_f_avg,
            'classification_accuracy': cls.accuracy,
            'classification_macro_precision': cls.macro_precision,
            'classification_macro_recall': cls.macro_recall,
            'classification_macro_f1': cls.macro_f1,
            'total_with_status_label': cls.total_with_label,
        },
        'items': rows,
    }


def compare_model_approaches(
    data_dir: str | Path,
    eval_file: str | Path,
    top_k: int = 3,
) -> dict[str, Any]:
    """
    Bandingkan evaluasi dataset memakai dua pendekatan:
    1. sbert_mt5
    2. mt5_langsung
    """

    # Fungsi ini menjalankan evaluasi model dua kali pada dataset yang sama.
    # Hasilnya dipakai untuk membandingkan ROUGE dan metrik klasifikasi
    # antara Pendekatan 1 dan Pendekatan 2.
    sbert_mt5 = evaluate_model_with_rouge(
        data_dir=data_dir,
        eval_file=eval_file,
        pendekatan='sbert_mt5',
        top_k=top_k,
    )
    mt5_langsung = evaluate_model_with_rouge(
        data_dir=data_dir,
        eval_file=eval_file,
        pendekatan='mt5_langsung',
        top_k=top_k,
    )

    s1 = sbert_mt5['summary']
    s2 = mt5_langsung['summary']

    return {
        'sbert_mt5': sbert_mt5,
        'mt5_langsung': mt5_langsung,
        'comparison': {
            'total_data_uji': s1['total_data_uji'],
            'avg_rouge1_f_sbert_mt5': s1['avg_rouge1_f'],
            'avg_rouge1_f_mt5_langsung': s2['avg_rouge1_f'],
            'classification_accuracy_sbert_mt5': s1['classification_accuracy'],
            'classification_accuracy_mt5_langsung': s2['classification_accuracy'],
            'classification_macro_f1_sbert_mt5': s1['classification_macro_f1'],
            'classification_macro_f1_mt5_langsung': s2['classification_macro_f1'],
            'selisih_avg_rouge1_f': round(abs(s1['avg_rouge1_f'] - s2['avg_rouge1_f']), 4),
            'selisih_accuracy': round(abs(s1['classification_accuracy'] - s2['classification_accuracy']), 4),
            'selisih_macro_f1': round(abs(s1['classification_macro_f1'] - s2['classification_macro_f1']), 4),
            'pendekatan_rouge_tertinggi': (
                'sbert_mt5'
                if s1['avg_rouge1_f'] >= s2['avg_rouge1_f']
                else 'mt5_langsung'
            ),
            'pendekatan_accuracy_tertinggi': (
                'sbert_mt5'
                if s1['classification_accuracy'] >= s2['classification_accuracy']
                else 'mt5_langsung'
            ),
        },
    }
