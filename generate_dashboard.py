#!/usr/bin/env python3
"""Generate a static HTML dashboard from jobs_database.csv.

Usage:
    python generate_dashboard.py
    python generate_dashboard.py --csv PATH --out PATH

Standard library only. Reads the CSV with csv.DictReader so missing
columns (older 21-column files vs the newer 25-column layout) are
tolerated via .get(..., "").
"""

import argparse
import csv
import html
import os
from collections import Counter
from datetime import datetime, timezone

# Expected columns (newest 25-column layout); older files may lack the
# last four (sub_skor, pengalaman_tahun, pendidikan, skor_cv).
COLUMNS = [
    "job_id", "tanggal_ditemukan", "judul", "perusahaan", "lokasi",
    "tipe", "level", "skor", "skill_cocok", "skill_belum_terlihat",
    "kebutuhan", "link", "status", "tanggal_lamar", "catatan",
    "deskripsi_lengkap", "tanggal_posting", "mode_kerja", "durasi",
    "gaji_tertera", "jumlah_pelamar", "sumber", "sub_skor",
    "pengalaman_tahun", "pendidikan", "skor_cv",
]


def parse_score(value):
    """Return the numeric score, or None if missing/invalid."""
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def fmt_score(value):
    """Format a score like 86 or 86.5 without a trailing '.0'."""
    if value is None:
        return "-"
    if float(value).is_integer():
        return str(int(value))
    return str(value)


def read_jobs(csv_path):
    """Read jobs from CSV, tolerating missing columns."""
    jobs = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            # DictReader yields None for missing trailing fields; guard.
            row = {k: (v if v is not None else "") for k, v in row.items()}
            jobs.append({
                "judul": row.get("judul", ""),
                "perusahaan": row.get("perusahaan", ""),
                "lokasi": row.get("lokasi", ""),
                "tipe": row.get("tipe", ""),
                "level": row.get("level", ""),
                "skor": parse_score(row.get("skor", "")),
                "link": row.get("link", ""),
                "status": row.get("status", "") or "Belum dilamar",
                "mode_kerja": row.get("mode_kerja", ""),
                "sumber": row.get("sumber", ""),
            })
    return jobs


def build_html(jobs, generated_at):
    """Render the full dashboard page (inline CSS, no external JS/CDN)."""
    total = len(jobs)
    scores = [j["skor"] for j in jobs if j["skor"] is not None]
    avg = sum(scores) / len(scores) if scores else 0.0
    ge80 = sum(1 for s in scores if s >= 80)

    status_counts = Counter(j["status"] or "Belum dilamar" for j in jobs)
    mode_counts = Counter(j["mode_kerja"] or "-" for j in jobs)
    source_counts = Counter(j["sumber"] or "-" for j in jobs)

    # Sort by score descending; unscored jobs last, stable order otherwise.
    ordered = sorted(
        jobs,
        key=lambda j: (j["skor"] is None, -(j["skor"] or 0)),
    )

    def chips(counter, title):
        items = "".join(
            "<li><span>{}</span><strong>{}</strong></li>".format(
                html.escape(str(k)), v
            )
            for k, v in sorted(counter.items())
        )
        return (
            '<section class="card"><h2>{}</h2><ul class="chips">{}</ul></section>'
            .format(html.escape(title), items)
        )

    rows = []
    for j in ordered:
        title = html.escape(j["judul"])
        if j["link"]:
            title = '<a href="{}" target="_blank" rel="noopener">{}</a>'.format(
                html.escape(j["link"], quote=True), title
            )
        rows.append(
            "<tr>"
            "<td class=\"score\">{}</td>"
            "<td>{}</td>"
            "<td>{}</td>"
            "<td>{}</td>"
            "<td>{}</td>"
            "<td>{}</td>"
            "<td>{}</td>"
            "<td>{}</td>"
            "<td>{}</td>"
            "</tr>".format(
                fmt_score(j["skor"]),
                title,
                html.escape(j["perusahaan"]),
                html.escape(j["lokasi"]),
                html.escape(j["tipe"]),
                html.escape(j["level"]),
                html.escape(j["mode_kerja"] or "-"),
                html.escape(j["sumber"] or "-"),
                html.escape(j["status"]),
            )
        )

    return """<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dashboard Lowongan — LinkedIn Job Alert</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
         background: #f4f6f8; color: #1c2333; line-height: 1.5; }}
  header {{ background: #0a66c2; color: #fff; padding: 20px 16px; }}
  header h1 {{ margin: 0 0 4px; font-size: 1.4rem; }}
  header p {{ margin: 0; opacity: .85; font-size: .9rem; }}
  main {{ max-width: 1100px; margin: 0 auto; padding: 16px; }}
  .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
           gap: 12px; margin-bottom: 16px; }}
  .stat {{ background: #fff; border-radius: 10px; padding: 14px;
          box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .stat .num {{ font-size: 1.8rem; font-weight: 700; color: #0a66c2; }}
  .stat .lbl {{ font-size: .85rem; color: #5b6472; }}
  .card {{ background: #fff; border-radius: 10px; padding: 14px 16px;
          margin-bottom: 16px; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .card h2 {{ margin: 0 0 8px; font-size: 1.05rem; }}
  ul.chips {{ list-style: none; margin: 0; padding: 0;
             display: flex; flex-wrap: wrap; gap: 8px; }}
  ul.chips li {{ background: #eef4fb; border: 1px solid #d6e4f2;
                 border-radius: 999px; padding: 4px 12px; font-size: .9rem; }}
  ul.chips li strong {{ margin-left: 6px; color: #0a66c2; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: .92rem;
           min-width: 720px; }}
  th, td {{ text-align: left; padding: 8px 10px;
            border-bottom: 1px solid #e3e8ee; vertical-align: top; }}
  th {{ background: #f0f3f6; position: sticky; top: 0; }}
  td.score {{ font-weight: 700; color: #0a66c2; text-align: center; }}
  th.score {{ text-align: center; }}
  a {{ color: #0a66c2; text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  footer {{ text-align: center; color: #5b6472; font-size: .85rem;
           padding: 8px 16px 24px; }}
  @media (max-width: 600px) {{
    header h1 {{ font-size: 1.15rem; }}
    .stat .num {{ font-size: 1.4rem; }}
    main {{ padding: 12px; }}
  }}
</style>
</head>
<body>
<header>
  <h1>Dashboard Lowongan — LinkedIn Job Alert</h1>
  <p>Dibuat: {} UTC &middot; {} lowongan</p>
</header>
<main>
  <div class="stats">
    <div class="stat"><div class="num">{}</div><div class="lbl">Total lowongan</div></div>
    <div class="stat"><div class="num">{:.1f}</div><div class="lbl">Rata-rata skor</div></div>
    <div class="stat"><div class="num">{}</div><div class="lbl">Skor &ge; 80</div></div>
  </div>
  {}
  {}
  {}
  <section class="card">
    <h2>Semua Lowongan (diurutkan skor tertinggi)</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th class="score">Skor</th>
            <th>Judul</th>
            <th>Perusahaan</th>
            <th>Lokasi</th>
            <th>Tipe</th>
            <th>Level</th>
            <th>Mode</th>
            <th>Sumber</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {}
        </tbody>
      </table>
    </div>
  </section>
</main>
<footer>Dashboard statis — dibuat otomatis dari jobs_database.csv.</footer>
</body>
</html>
""".format(
        html.escape(generated_at),
        total,
        total,
        avg,
        ge80,
        chips(status_counts, "Per Status"),
        chips(mode_counts, "Per Mode Kerja"),
        chips(source_counts, "Per Sumber"),
        "\n          ".join(rows),
    )


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        description="Buat dashboard HTML dari jobs_database.csv."
    )
    parser.add_argument(
        "--csv", default=os.path.join(here, "jobs_database.csv"),
        help="Path file CSV (default: jobs_database.csv di folder skrip).",
    )
    parser.add_argument(
        "--out", default=os.path.join(here, "jobs_dashboard.html"),
        help="Path file HTML hasil (default: jobs_dashboard.html di folder skrip).",
    )
    args = parser.parse_args()

    jobs = read_jobs(args.csv)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    page = build_html(jobs, generated_at)

    with open(args.out, "w", encoding="utf-8") as f:
        f.write(page)

    print("Dibaca: {} lowongan dari {}".format(len(jobs), args.csv))
    print("Ditulis: {}".format(args.out))


if __name__ == "__main__":
    main()
