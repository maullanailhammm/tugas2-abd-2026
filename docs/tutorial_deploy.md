# Tutorial Deploy dan CI/CD — Tugas 2

Tutorial ini membawa repo tim dari laptop sampai dashboard **live** di internet, dengan alur kerja yang menjaga agar hanya kode yang lolos test yang tampil ke publik.

Untuk Global Earthquake Analytics, pipeline mengolah katalog USGS menjadi empat artefak Parquet/metadata. Aplikasi membaca artefak lokal secara default atau dataset publik `maullanailhammm/global-earthquake-analytics` pada revisi tetap `cf561def55aad6552dc599fb7bd0b0508b3ffb26` melalui `hf://`. `Dockerfile` hanya untuk reproduksi lokal; target hosting publik adalah Streamlit Community Cloud.

```text
 laptop anggota          GitHub (fork tim)                                  Internet
┌──────────────┐  push  ┌─────────────────────┐  merge  ┌──────┐  deploy  ┌──────────────────────────┐
│ branch fitur │ ─────▶ │ Pull Request         │ ──────▶ │ main │ ───────▶ │ Streamlit Community Cloud│
└──────────────┘        │ ✓ CI: lint + test    │         └──────┘ otomatis │ https://nama.streamlit.app│
                        │ ✓ review 1 anggota   │                           └────────────┬─────────────┘
                        └─────────────────────┘                                        │ hf://
                                                         ┌─────────────────────────────▼──┐
                                                         │ HuggingFace Datasets (Parquet) │
                                                         └────────────────────────────────┘
```

| Platform | Fungsi | Biaya |
|---|---|---|
| **GitHub** | Kode, pull request, CI (GitHub Actions) | Gratis (repo publik) |
| **HuggingFace Datasets** | Menyimpan Parquet hasil olahan yang terlalu besar untuk GitHub | Gratis |
| **Streamlit Community Cloud** | Menjalankan dashboard secara publik | Gratis, tanpa kartu kredit |

> **Mengapa bukan HuggingFace Spaces?** Sejak 2026, Space dengan SDK Docker di akun gratis mensyaratkan langganan PRO ($9/bulan). HuggingFace Datasets tetap gratis, jadi hanya hosting aplikasinya yang pindah.

**Siapa mengerjakan apa:**

| Langkah | Dikerjakan oleh |
|---|---|
| 1. Sinkronkan fork dengan template | Repo & Deploy Maintainer |
| 2. Kelola dataset Parquet di Hugging Face | Data Backend |
| 3. Aktifkan CI dan branch protection | Repo & Deploy Maintainer |
| 4. Alur kerja branch dan pull request | **Semua anggota** |
| 5. Deploy ke Streamlit Community Cloud | Repo & Deploy Maintainer |
| 6. Menjalankan dengan Docker (lokal) | Repo & Deploy Maintainer |
| 7. Rilis `v1.0` | Repo & Deploy Maintainer |
| 8. Jaga dashboard tetap aktif (cron) | Repo & Deploy Maintainer |
| 9. Pipeline dan pembaruan dataset | Data Backend + Maintainer |

> **Penting:** Maintainer sebaiknya **pemilik fork**. Di repo milik akun pribadi, hanya pemilik yang bisa membuka *Settings* (branch protection, Actions). Jika fork tim dibuat oleh anggota lain, pemilik fork itulah yang menjadi Maintainer, atau pindahkan kepemilikan lewat *Settings → General → Transfer ownership*.

---

## Langkah 1 — Sinkronkan fork dengan template terbaru

Template `UMM-GURU/tugas2-abd-2026` diperbarui (deploy ke Streamlit Community Cloud, folder `tests/`, rubrik peran). Fork tim tidak ikut berubah otomatis.

**Cara A, dari GitHub:** buka fork tim, klik **Sync fork → Update branch**.

**Cara B, dari terminal** (jika muncul konflik, misalnya karena `README.md` atau `app.py` sudah diubah tim):

```bash
git remote add upstream https://github.com/UMM-GURU/tugas2-abd-2026.git   # sekali saja
git fetch upstream
git merge upstream/main
# Jika konflik: pertahankan implementasi proyek (pipeline, dashboard, remote HF,
# CI regression, Docker, analytics, runtime profiles, identitas, dan cron),
# lalu integrasikan ketentuan terbaru dosen tanpa mengambil kode contoh template.
# Stage hanya berkas yang sudah ditinjau dan diselesaikan konfliknya.
# Hindari `git add .` agar dataset lokal dan file lain tidak ikut masuk.
# Lanjutkan dengan commit dan push melalui PR sesuai kebijakan repository.
```

Setelah sinkron, setiap anggota menjalankan `git pull` di laptop masing-masing.

---

## Langkah 2 — Dataset Parquet di Hugging Face Datasets

GitHub menolak file > 100 MB, dan Streamlit Community Cloud menyediakan memori terbatas (sekitar 1 GB pada paket gratis). Karena itu aplikasi mengakses **Parquet hasil olahan**, bukan memuat CSV mentah ke memori.

Dataset proyek: [maullanailhammm/global-earthquake-analytics](https://huggingface.co/datasets/maullanailhammm/global-earthquake-analytics). Aplikasi memakai revision `cf561def55aad6552dc599fb7bd0b0508b3ffb26` agar file data dan metadata tetap konsisten. Artefak yang dibaca adalah `earthquake_features.parquet`, `temporal_calendar.parquet`, `iqr_thresholds.parquet`, dan `metadata.json`; semuanya harus tersedia pada akar revision tersebut.

### 2a. Siapkan akun dan token

1. Buat akun di [huggingface.co](https://huggingface.co).
2. Buka **Settings → Access Tokens → Create new token**, pilih tipe **Write**. Salin tokennya.
3. Login dari terminal (token **jangan** ditulis di kode atau di-commit):

```bash
pip install -U huggingface_hub
hf auth login          # tempel token saat diminta
```

### 2b. Unggah folder Parquet

```bash
# Membuat dataset (publik) jika belum ada, lalu mengunggah isi data/processed/ ke akar dataset (.)
hf upload USERNAME_HF/nama-dataset data/processed . --repo-type dataset
```

Ganti `USERNAME_HF/nama-dataset`. Perintah yang sama dipakai lagi setiap kali data diperbarui. Cantumkan tautan dataset di `README.md` dan `data/README.md`.

### 2c. Pilih sumber data aplikasi

Aplikasi menggunakan `src.data_source` untuk membatasi sumber dan revision dataset. Mode lokal adalah default; untuk menjalankan mode remote di shell, setel variabel berikut sebelum Streamlit dimulai:

```bash
export ABD_DATA_SOURCE=remote
export ABD_HF_DATASET=maullanailhammm/global-earthquake-analytics
export ABD_HF_REVISION=cf561def55aad6552dc599fb7bd0b0508b3ffb26
streamlit run app.py
```

Pada PowerShell, gunakan `$env:ABD_DATA_SOURCE = "remote"` dan set variabel `ABD_HF_DATASET` serta `ABD_HF_REVISION` dengan nilai yang sama. Dataset publik tidak membutuhkan token. Jangan gunakan data mentah dalam dashboard; DuckDB membaca kolom yang dibutuhkan dan mengembalikan hasil terbatas untuk visualisasi.

---

## Langkah 3 — Aktifkan CI dan branch protection (Maintainer)

### 3a. Aktifkan GitHub Actions di fork

Di fork, GitHub Actions **nonaktif secara default**. Buka tab **Actions**, lalu klik **I understand my workflows, go ahead and enable them**.

Workflow `.github/workflows/lint_check.yml` (job `validate`) berjalan setiap push dan PR:

| Langkah | Tujuan |
|---|---|
| `pip install -r requirements-dev.txt` | Memasang dependensi runtime berpinned dan alat pengembangan |
| `python -m compileall -q src scripts tests app.py` | Memeriksa sintaks modul, skrip, test, dan aplikasi |
| `ruff check src scripts tests app.py --select=E9,F63,F7,F82` | Memeriksa error fatal Python |
| Dataset-independent regression tests | Menjalankan test analytics, dashboard views/story, data source, dan runtime profile tanpa dataset besar |
| `test -f docs/architecture.md` | Dokumen arsitektur ada |

Push satu commit apa saja agar workflow berjalan sekali; nama job `validate` baru bisa dipilih di 3b setelah pernah berjalan.

Job `dataset-regression` berjalan hanya jika kedua repository variables `HF_DATASET_REPO_ID` dan `HF_DATASET_REVISION` tersedia. Job ini memvalidasi SHA revisi 40 karakter, mengunduh dataset yang dipatok, lalu menjalankan seluruh `tests/`. Tambahkan `HF_TOKEN` sebagai Actions Secret hanya jika dataset memerlukan autentikasi.

Untuk dataset proyek saat ini, gunakan `HF_DATASET_REPO_ID=maullanailhammm/global-earthquake-analytics` dan `HF_DATASET_REVISION=cf561def55aad6552dc599fb7bd0b0508b3ffb26`.

### 3b. Lindungi branch `main`

Buka **Settings → Branches → Add classic branch protection rule** (atau **Add branch ruleset**), *Branch name pattern*: `main`, lalu centang:

- ☑ **Require a pull request before merging**
  - ☑ **Require approvals**: 1
- ☑ **Require status checks to pass before merging**
  - Cari dan tambahkan **`validate`**
  - ☑ **Require branches to be up to date before merging**
- ☑ **Do not allow bypassing the above settings** (berlaku juga untuk pemilik repo)

Klik **Create**. Sejak saat ini, `git push origin main` ditolak dan semua perubahan harus lewat PR yang lolos CI dan di-review (Langkah 4).

> **Mengapa penting?** Streamlit Community Cloud mendeploy **setiap** perubahan di `main` tanpa menunggu CI. Branch protection adalah satu-satunya gerbang yang mencegah kode rusak tampil ke publik.

---

## Langkah 4 — Alur kerja branch dan pull request (semua anggota)

Setelah Maintainer menyelesaikan Langkah 3, `main` terkunci: **tidak ada yang bisa push langsung ke `main`**. Setiap pekerjaan masuk lewat pull request (PR).

```bash
git switch main && git pull                      # mulai dari main terbaru
git switch -c backend/kueri-tren-bulanan         # satu branch per pekerjaan
# ... edit, jalankan, uji ...
git add src/queries.py tests/test_queries.py
git commit -m "Tambah kueri tren bulanan per wilayah"
git push -u origin backend/kueri-tren-bulanan
```

Lalu di GitHub:

1. Klik **Compare & pull request**. Isi judul dan deskripsi singkat: apa yang diubah dan cara mengujinya.
2. Tunggu tanda **✓** dari GitHub Actions. Jika **✗**, klik *Details*, baca baris error pertama, perbaiki, lalu push lagi ke branch yang sama (PR ikut diperbarui).
3. Minta satu anggota lain me-**review** (*Reviewers* di kanan). Reviewer membaca perubahan, lalu **Approve** atau memberi komentar.
4. Setelah ✓ dan disetujui, klik **Merge pull request**, lalu **Delete branch**.

Beberapa kebiasaan yang dinilai:

- **Nama branch** diawali peran: `backend/...`, `frontend/...`, `infra/...`.
- **Pesan commit** menjelaskan isi perubahan ("Tambah filter rentang tanggal"), bukan "update" atau "fix".
- **Commit kecil dan sering**, dicicil per fase, bukan satu commit besar menjelang deadline.
- **Kerjakan di wilayah peran sendiri.** Nilai peran dihitung dari commit akun Anda di file-file peran Anda.

**Menguji sebelum push** (dari akar repo):

```bash
python -m pytest -q tests/test_advanced_analytics.py tests/test_dashboard_story.py tests/test_dashboard_views.py tests/test_data_source.py tests/test_runtime_config.py
ruff check src scripts tests app.py --select=E9,F63,F7,F82
streamlit run app.py
```

Untuk regresi berbasis dataset, siapkan `data/processed/` terlebih dahulu atau gunakan job `dataset-regression` di CI dengan repository variables yang dipatok. Test berbasis dataset tidak dapat dijalankan jika artefak tidak tersedia.

---

## Langkah 5 — Deploy ke Streamlit Community Cloud (Maintainer)

### 5a. Pastikan repo siap

Streamlit Community Cloud **tidak memakai `Dockerfile`**. Environment dibangun dari file-file berikut di akar repo:

| File | Isi | Wajib? |
|---|---|---|
| `app.py` | Aplikasi Streamlit | Ya |
| `requirements.txt` | Paket Python, satu per baris | Ya |
| `packages.txt` | Paket sistem (`apt-get`), satu per baris | Hanya jika perlu |
| `.streamlit/config.toml` | Tema dan konfigurasi Streamlit | Tidak |

Jika `Dockerfile` tim memasang paket lewat `apt-get`, salin nama paketnya ke `packages.txt`.

### 5b. Hubungkan akun

1. Buka [share.streamlit.io](https://share.streamlit.io), klik **Continue with GitHub**.
2. Izinkan Streamlit mengakses repo GitHub Anda.

### 5c. Buat aplikasi

Klik **Create app → Deploy a public app from GitHub**, lalu isi:

| Isian | Nilai |
|---|---|
| Repository | `USERNAME-PEMILIK/tugas2-abd-2026` |
| Branch | `main` |
| Main file path | `app.py` |
| App URL | nama pendek produk data tim, misalnya `cuaca-ekstrem-id` → `https://cuaca-ekstrem-id.streamlit.app` |

### 5d. Advanced settings

- **Python version: 3.12**, sama dengan CI dan `Dockerfile`. Versi Python tidak bisa diubah setelah deploy (harus hapus lalu deploy ulang).
- **Secrets** (format TOML): pilih sumber remote dan profil yang sesuai batas memori cloud:

```toml
ABD_DATA_SOURCE = "remote"
ABD_HF_DATASET = "maullanailhammm/global-earthquake-analytics"
ABD_HF_REVISION = "cf561def55aad6552dc599fb7bd0b0508b3ffb26"
ABD_RUNTIME_PROFILE = "constrained"
```

`app.py` membaca pengaturan tersebut dari `st.secrets` sebelum memuat backend. Variabel lingkungan yang sudah disetel tetap memiliki prioritas. Dataset proyek bersifat publik sehingga token tidak diperlukan. Jangan menyimpan token atau kredensial di repository (`.streamlit/secrets.toml` dan `.env` sudah masuk `.gitignore`).

Klik **Deploy**. Build pertama butuh beberapa menit. Pantau log di panel kanan bawah (**Manage app**).

### 5e. Setelah live

- **Deploy otomatis.** Setiap merge ke `main` langsung tampil dalam hitungan detik. Jika `requirements.txt` berubah, environment dibangun ulang (lebih lama).
- **Log dan reboot.** Buka aplikasi, klik **Manage app** di kanan bawah. Dari sana bisa melihat log, **Reboot app**, dan mengubah Secrets.
- **Aplikasi tidur setelah sekitar 12 jam tanpa pengunjung.** Pengunjung akan melihat tombol **"Yes, get this app back up!"**, dan aplikasi bangun dalam kurang dari satu menit. Langkah 8 membuat GitHub Actions mengunjungi dashboard secara berkala agar tidak tidur. Tetap buka dashboard beberapa menit sebelum merekam video.
- **Batas sumber daya** sekitar 1 GB memori pada paket gratis. Profil `constrained` membatasi DuckDB ke 512 MB dan satu thread; jika muncul *"This app has gone over its resource limits"*, kurangi hasil yang dimuat atau divisualisasikan.
- **Uji dari HP**, bukan hanya dari laptop sendiri, lalu tulis URL-nya di `README.md`.

---

## Langkah 6 — Menjalankan dengan Docker secara lokal (Maintainer)

`Dockerfile` tidak dipakai untuk deploy, tetapi dinilai sebagai bukti bahwa aplikasi bisa dijalankan di komputer mana pun:

```bash
docker build -t global-earthquake-analytics .
docker run --rm -p 8501:8501 -e ABD_DATA_SOURCE=remote -e ABD_RUNTIME_PROFILE=constrained global-earthquake-analytics
```

Buka http://localhost:8501. Perintah di atas memakai dataset HF dan profil runtime terbatas; variabel `ABD_HF_DATASET` serta `ABD_HF_REVISION` dapat ditambahkan jika memakai revision selain default. Untuk sumber lokal, container harus memiliki empat artefak di `data/processed/`.

---

## Langkah 7 — Rilis `v1.0` (Maintainer)

Saat versi final sudah di `main` dan live:

1. Buka **Releases → Draft a new release**.
2. **Choose a tag**: ketik `v1.0`, pilih *Create new tag on publish*, target `main`.
3. Isi judul, ringkasan fitur, tautan dashboard live, dan tautan video demo.
4. Klik **Publish release**.

Commit yang ditandai `v1.0` adalah versi yang dinilai.

---

## Langkah 8 — Jaga dashboard tetap aktif dengan cron (Maintainer)

Streamlit Community Cloud menidurkan aplikasi setelah sekitar 12 jam tanpa pengunjung. Dosen atau pengguna yang membuka dashboard saat tidur harus menunggu aplikasi dibangunkan. Template sudah menyediakan workflow yang **mengunjungi dashboard setiap 6 jam** dengan browser headless:

| File | Fungsi |
|---|---|
| `.github/workflows/jaga_app_aktif.yml` | Jadwal `cron` setiap 6 jam + tombol jalankan manual |
| `.github/scripts/bangunkan_app.py` | Membuka dashboard dengan Playwright (Chromium), mengklik **"Yes, get this app back up!"** jika aplikasi tidur, dan menunggu sampai antarmuka Streamlit tampil |

**Mengapa tidak cukup `curl` setiap 12 jam?**

- Permintaan HTTP biasa (`curl`, `wget`) hanya mengambil halaman pembungkus. Aplikasi Streamlit baru berjalan saat **browser** membuka koneksi WebSocket, jadi kunjungan `curl` tidak dihitung dan tidak bisa mengklik tombol bangun.
- Jadwal GitHub Actions bisa **terlambat** beberapa menit sampai beberapa puluh menit. Jadwal tepat 12 jam berisiko kalah cepat dari batas tidur, sehingga dipakai setiap 6 jam.

### 8a. Isi URL dashboard

Di repo GitHub: **Settings → Secrets and variables → Actions → Variables → New repository variable**.

| Nama | Nilai |
|---|---|
| `STREAMLIT_URL` | `https://nama-app.streamlit.app` (sama dengan tautan di README) |

URL bukan rahasia, jadi disimpan di *Variables*, bukan *Secrets*. Selama variabel ini kosong, workflow dilewati (tidak gagal).

### 8b. Isi workflow

```yaml
on:
  schedule:
    - cron: "17 */6 * * *"      # menit 17 setiap 6 jam (UTC) ≈ 07:17, 13:17, 19:17, 01:17 WIB
  workflow_dispatch:

jobs:
  kunjungi:
    if: vars.STREAMLIT_URL != ''
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: |
          pip install playwright==1.65.3
          python -m playwright install --with-deps chromium
      - run: python .github/scripts/bangunkan_app.py
        env:
          STREAMLIT_URL: ${{ vars.STREAMLIT_URL }}
```

Menit `17` sengaja bukan `0`, karena awal jam adalah waktu tersibuk GitHub Actions dan jadwal di menit 0 paling sering terlambat. Format `cron`: `menit jam tanggal bulan hari-dalam-minggu`, selalu dalam **UTC** (WIB = UTC+7); periksa ekspresinya di [crontab.guru](https://crontab.guru).

### 8c. Aktifkan dan uji

1. Pastikan GitHub Actions sudah aktif di fork (Langkah 3a).
2. Buka tab **Actions → Jaga Dashboard Tetap Aktif**. Di fork, workflow terjadwal bisa nonaktif: klik **Enable workflow** jika tombol itu muncul.
3. Klik **Run workflow**. Log yang benar berisi `Aplikasi tampil setelah ... detik.`
4. Jika run gagal (merah), GitHub mengirim email ke Maintainer. Buka log run:

| Pesan di log | Arti | Solusi |
|---|---|---|
| `URL salah, aplikasi dihapus, atau aplikasi privat` | `STREAMLIT_URL` salah atau aplikasi tidak publik | Salin ulang URL dari Streamlit; pastikan aplikasi publik |
| `Aplikasi tidak tampil dalam 180 detik` | Aplikasi error saat start (mis. paket hilang, memori habis) | Lihat log di **Manage app**; tangkapan layar ada di *Artifacts* run tersebut |

### 8d. Batasan yang perlu diketahui

- Jadwal hanya berjalan dari workflow di branch `main`.
- GitHub **menonaktifkan** workflow terjadwal di repo publik yang tidak ada aktivitas commit selama 60 hari. Setelah tugas selesai, aplikasi akan kembali tidur jika repo tidak disentuh.
- Workflow ini hanya mencegah tidur. Jika aplikasi crash atau melewati batas memori, kunjungan berkala tidak memperbaikinya; periksa log di **Manage app**.

---

## Langkah 9 — Pipeline data dan pembaruan dataset

Pipeline proyek direkam pada notebook `01_data_validation.ipynb` sampai `10_advanced_analytics.ipynb`, dengan fungsi reusable di `src/`. Skrip di `scripts/` saat ini digunakan untuk benchmark dan profiling; repository ini **tidak** memiliki workflow harian untuk mengunduh atau mengunggah ulang dataset.

Jika dataset perlu diperbarui, jalankan pipeline dan regression tests terhadap salinan kerja yang berisi data, tinjau seluruh artefak, lalu publikasikan versi baru ke Hugging Face Datasets. Setelah publikasi, pin revision baru di konfigurasi aplikasi dan perbarui `HF_DATASET_REPO_ID` serta `HF_DATASET_REVISION` pada Actions Variables agar job dataset-regression memvalidasi data yang sama. Jangan menimpa revision yang sedang dipakai sebelum artefak dan metadata tervalidasi.

Satu-satunya jadwal cron yang disediakan repository adalah `.github/workflows/jaga_app_aktif.yml` untuk menjaga dashboard tetap aktif (Langkah 8). Jika kelak menambahkan pipeline terjadwal, buat job terpisah yang menjalankan skrip pipeline yang benar-benar tersedia, validasi data sebelum unggah, dan simpan token hanya sebagai Actions Secret.

---

## Troubleshooting

| Gejala | Penyebab umum | Solusi |
|---|---|---|
| Tab Actions kosong, CI tidak jalan | Actions di fork belum diaktifkan | Langkah 3a |
| `validate` tidak muncul di daftar status check | Workflow belum pernah berjalan | Push satu commit, tunggu selesai, ulangi 3b |
| `git push origin main` ditolak | Branch protection aktif (memang seharusnya) | Buat branch dan PR (Langkah 4) |
| CI ✗ di `pytest` | Test gagal atau kueri berubah | Jalankan `python -m pytest -q` di laptop, baca pesan `assert` pertama |
| Log Streamlit: `ModuleNotFoundError` | Paket belum ada di `requirements.txt` | Tambahkan paketnya, push lewat PR |
| *This app has gone over its resource limits* | Data terlalu besar dimuat ke memori | Agregasi di pipeline, baca hanya kolom/baris yang perlu, pakai `@st.cache_data` |
| `HTTP 401/404` saat membaca `hf://` | Dataset privat, salah nama, atau salah path file | Periksa URL di halaman dataset; jadikan publik atau isi `HF_TOKEN` |
| Perubahan di `main` tidak tampil | Aplikasi diarahkan ke branch lain, atau build gagal | Periksa *Settings* aplikasi dan log di **Manage app**, lalu **Reboot app** |
| Dashboard tetap tidur walau ada workflow jaga | `STREAMLIT_URL` kosong, workflow belum di-enable, atau run gagal | Langkah 8c |
| Pengaturan remote HF di Streamlit Cloud tidak diterapkan | Secrets belum diisi atau nama key tidak cocok | Langkah 5d; gunakan `ABD_DATA_SOURCE`, `ABD_HF_DATASET`, `ABD_HF_REVISION`, dan `ABD_RUNTIME_PROFILE` |
| Dataset-regression dilewati | `HF_DATASET_REPO_ID` atau `HF_DATASET_REVISION` belum disetel | Tambahkan kedua repository variables; gunakan revision SHA 40 karakter |
| Jalan di laptop, gagal di cloud | Path absolut, file data tidak ada di repo, beda versi Python | Pakai path relatif atau `hf://`, samakan Python 3.12 |
