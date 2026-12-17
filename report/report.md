# Rashomon (ラショウモン) — Ransomware-Ready Backup

**Mata Kuliah:** Keamanan Jaringan Komputer (ET234302) — Proyek Akhir (Ide 8)
**Institusi:** Institut Teknologi Sepuluh Nopember (ITS), FTEIC — Semester Ganjil 2026/2027
**Tim:** Rashomon (Kelompok 2 - KJK C)

---

## 1. Ringkasan Eksekutif & Arsitektur

### 1.1 Ringkasan Eksekutif

Serangan ransomware modern menargetkan server produksi terlebih dahulu, lalu segera mengincar infrastruktur backup. Implementasi backup konvensional umumnya gagal saat terjadi kompromi karena empat kelemahan struktural: (1) server produksi menyimpan kredensial *push* backup yang dapat disalahgunakan penyerang untuk menghapus atau mengenkripsi salinan backup; (2) direktori "immutabel" yang berada di dalam server backup tetap dapat dihapus oleh akun `root` server tersebut; (3) agen deteksi yang berjalan di server produksi dapat dimatikan oleh penyerang; dan (4) prosedur pemulihan (*restore*) jarang diuji secara terukur dari ujung ke ujung.

**Rashomon** (*Ransomware-Ready Backup*, RRB) adalah arsitektur backup dan pemulihan berzona (*zoned architecture*) di Microsoft Azure yang berasumsi bahwa lingkungan produksi dapat terkompromi, namun memastikan kompromi tersebut tidak berujung pada kehilangan data. Jaminan utama Rashomon dirangkum dalam satu kalimat:

> **Salinan bersih tetap selamat, dan pemulihannya terukur.** (*A clean copy survives, and the restore is timed.*)

Secara konkret, Rashomon menegakkan empat prinsip pertahanan berlapis (*defense-in-depth*):

1. **Isolasi *Pull-Only* & Asimetri Kredensial (`P-1`, `P-3`):** Server produksi (`app-01`, `db-01`) tidak menjalankan agen backup, tidak menyimpan kredensial backup, dan tidak menginisiasi koneksi apa pun ke zona backup. `bkup-01` menarik direktori pantauan melalui mount `sshfs` *read-only* pada TCP port 22 menggunakan akun `internal-sftp` ter-chroot yang kunci privatnya hanya tersimpan di `bkup-01`. Port 873 (`rsync`) dihapus sepenuhnya dari sistem `[E-03]`.
2. **Immutabilitas pada Lapisan *Control Plane* (`P-2`):** Snapshot lokal `restic` yang bersifat *append-only* (`forget`/`prune` dinonaktifkan selama jendela proteksi; 27+ generasi tercatat `[E-09]`, dengan sebagian snapshot `app-01` sempat berisi direktori kosong akibat insiden `[E-20]`) direplikasi ke container **Azure Blob Storage WORM** (`strrbhub/worm-backups`) dengan **kebijakan retensi berbasis waktu 30 hari tingkat versi (*version-level immutability*)** (`D-16`), yang telah **dikunci permanen** melalui ARM pada 16 Desember 2026 (`E-06`, tidak dapat diubah hingga 15 Januari 2027). Proses penyalinan WORM menggunakan **Managed Identity** `bkup-01` alih-alih SAS *create-only* (`D-18`); catatan deviasi `P-2` dan `P-3` dijelaskan secara terbuka pada §8.2. Uji pasca-penguncian memastikan penghapusan ditolak dengan **HTTP 409** (`E-07`).
3. **Deteksi *Out-of-Band* & Penghentian *Fail-Safe* (`P-5a`, `P-5b`, `P-5c`):** Otoritas deteksi berada di zona manajemen (`mgmt-01`), yang menarik *diff* daftar file produksi setiap ≤30 detik. Saat terjadi perubahan massal (>200 file dalam 10 menit), `mgmt-01` memicu alert dalam **13,1 detik** (`≤120 detik`, teks kebijakan **verbatim** dengan **0 drift** `[E-11]`) serta menjalankan penghentian dua-host (*two-host abort*) dan karantina `systemctl mask` pada layanan backup `[E-12]`. Drop firewall (`38,7 detik` `[E-14]`) dan percobaan penghapusan blob (`[E-13]`) dicatat sebagai alert dan bukti penolakan (`deny/1`). Emisi alert *credential-abuse* serta verifikasi latensi pengiriman alert Azure ≤120 detik secara ujung-ke-ujung masih menunggu verifikasi lanjutan.
4. **Pemulihan Terukur & Terverifikasi Checksum (`P-6`, `P-7`):** Pemulihan memilih **ID versi immutabel** (`D-16`) dengan target RTO ≤30 menit dan RPO 24 jam. Uji *warm-VM restore* S3 pada `restore-01` mencocokkan **321/321 (100%) checksum baseline** (`E-15`), sedangkan eksekusi playbook bangun ulang `bkup-01` yang berhasil mencocokkan kedua baseline dalam **10 menit 35 detik** (`E-17`). Kedua catatan waktu tersebut tidak menyertakan waktu *cold boot* ataupun provisi awal dan percobaan sebelumnya yang gagal, sehingga belum menetapkan total waktu pemulihan sejak kehilangan VM awal.

### 1.2 Diagram Arsitektur & Pembagian Zona

Topologi Rashomon memanfaatkan **dua langganan Azure for Students yang dihubungkan melalui *cross-tenant VNet peering*** — keputusan arsitektur terencana (`D-11`, `D-14`) untuk memenuhi batas kuota 6 vCPU per wilayah pada akun mahasiswa. **Hub VNet** (`10.11.0.0/16`, langganan M1 `e47e2951`) menampung zona firewall, zona produksi, dan akun penyimpanan WORM `strrbhub` (`D-15`), sedangkan **Peer VNet** (`10.12.0.0/16`, langganan rekan tim `39677d40`) menampung zona backup dan zona manajemen/pemulihan. Peering dua arah dengan *forwarded traffic* serta **UDR simetris di kedua sisi** memaksa seluruh trafik antar-zona melewati `fw-01` (`10.11.99.5`) dengan *IP forwarding* aktif (`D-12`) `[E-01]` `[E-02]` `[E-03]`. Karena VM Azure seri-B memiliki batas 1 NIC, `fw-01` menerapkan batas zona menggunakan ***nftables named sets* (`ip saddr` / `ip daddr`)**.

```mermaid
flowchart LR
    subgraph HUB["Hub VNet 10.11.0.0/16 (Langganan M1)"]
        subgraph Prod["Zona Produksi (snet-app & snet-db)"]
            APP["app-01 (10.11.10.5)<br/>Direktori pantauan: /srv/pubfiles<br/>sshd :22 (chroot internal-sftp + rrb-listing)"]
            DB["db-01 (10.11.20.5)<br/>Direktori dump DB<br/>sshd :22 (chroot internal-sftp)"]
        end

        subgraph FW["Zona Firewall (snet-fw)"]
            FW01["fw-01 (10.11.99.5)<br/>nftables named sets (saddr/daddr)<br/>UDR transit + logged DROP"]
        end
    end

    subgraph PEER["Peer VNet 10.12.0.0/16 (Langganan Rekan Tim, Cross-Tenant Peering)"]
        subgraph Bkup["snet-backup (Zona Backup)"]
            BKUP["bkup-01 (10.12.30.5)<br/>sshfs RO mount + restic 0.16.4 (append-only)<br/>worm-copy via Managed Identity (D-18)<br/>ABORT flag + systemctl mask gate"]
        end

        subgraph Mgmt["snet-mgmt (Zona Manajemen & Restore)"]
            MGMT["mgmt-01 (10.12.90.5)<br/>Evaluator (≤30 dtk diff, otoritas tunggal)<br/>fw-journald + Log Analytics pollers<br/>Grafana :3000 + API lokal :8443<br/>Ansible control node"]
            RESTORE["restore-01 (10.12.90.10)<br/>Target restore bersih & terisolasi<br/>Dideallocate di luar sesi drill"]
        end
    end

    WORM[("Azure Blob Storage<br/>strrbhub / worm-backups<br/>Version-Level WORM TERKUNCI 30 Hari (E-06)")]

    HUB <-. "VNet peering (Connected, semua trafik lewat fw-01)" .-> PEER
    BKUP -- "Pull-only SSH/SFTP :22 (NEW)" --> FW01
    FW01 -- "Diizinkan NEW (bkup -> prod :22)" --> APP
    FW01 -- "Diizinkan NEW (bkup -> prod :22)" --> DB
    APP -- "Diizinkan app -> db :5432 (D-13)" --> FW01
    APP -. "Prod -> Bkup :22 (DITOLAK & DICATAT)" .-> FW01
    MGMT -- "SSH :22 (listing / fw-journal / abort)" --> FW01
    FW01 -- "Diizinkan NEW (mgmt -> prod/bkup)" --> BKUP
    BKUP -- "HTTPS :443 Managed Identity (D-18)" --> WORM
    WORM -- "HTTPS :443 restore via version ID (D-16)" --> RESTORE
    MGMT -- "Log Analytics StorageBlobLogs (:443)" --> WORM
```

### 1.3 Inventaris Virtual Machine & Zona

| Host | Zona / Subnet | Alamat & Ukuran VM | Peran Utama | Akses Masuk Diizinkan |
|------|---------------|--------------------|-------------|-----------------------|
| `fw-01` | `snet-fw` (Hub) | `10.11.99.5` (`Standard_B2ats_v2`) | Router UDR inline & firewall `nftables` (named sets, default drop tercatat) | Transit via UDR (`nsg-edge`); SSH `:22` dari `mgmt-01` |
| `app-01` | `snet-app` (Hub) | `10.11.10.5` (`Standard_B2s_v2`) | Server aplikasi produksi + direktori decoy `/srv/pubfiles` (321 file) | SSH `:22` saja (dari `bkup-01` & `mgmt-01`) |
| `db-01` | `snet-db` (Hub) | `10.11.20.5` (`Standard_B2s_v2`) | Server basis data produksi + direktori dump terjadwal (3 dump) | SSH `:22` (`bkup-01`/`mgmt-01`); `:5432` dari `app-01` (`D-13`) |
| `bkup-01` | `snet-backup` (Peer) | `10.12.30.5` (`Standard_B2ats_v2`) | Penarik `sshfs` RO, repositori `restic 0.16.4`, pengunggah WORM (Managed Identity), gerbang abort | SSH `:22` dari `mgmt-01` saja |
| `mgmt-01` | `snet-mgmt` (Peer) | `10.12.90.5` (`Standard_B2als_v2`) | Evaluator deteksi tunggal, poller fw/Log Analytics, Flask JSON API (`:8443` loopback TLS), Grafana 13.4.0 (`:3000` loopback), Ansible | SSH `:22` (khusus kunci; pengaktifan ulang MFA masih tertunda); `:8443` & `:3000` khusus loopback |
| `restore-01` | `snet-mgmt` (Peer) | `10.12.90.10` (`Standard_B2ats_v2`) | Target pemulihan bersih dan terisolasi untuk drill S3 (dideallocate di luar drill) | SSH `:22` dari `mgmt-01` saja |

---

## 2. Kebijakan Keamanan (`P-1`…`P-7`, Verbatim Terkunci)

Seluruh klausul kebijakan di bawah ini disalin **secara verbatim (apa adanya)** dari sumber kebenaran tunggal yang telah dibekukan sejak D0 (`policies/policy.md`) agar tetap konsisten dengan mesin perender alert `lib/policy_render.py` dan uji drift `tools/policy_sync.py --check` (`0 drift`) `[E-19]`.

### P-1 — Backup isolation and credential asymmetry

Backup replication SHALL be pull-only from the dedicated backup zone: the backup server initiates every connection; the private pull key exists only on bkup-01; production systems hold no credentials that reach any backup resource; the backup zone accepts inbound connections only from mgmt-01.

### P-2 — Immutability and retention

Recovery data SHALL reside in WORM (immutable) storage under a container-level time-based retention of 30 days, locked before first upload; deletion or modification of locked recovery data SHALL be denied to every identity, including the backup service identity, before retention expiry.

### P-3 — Least-privilege backup identity

The backup service identity SHALL be non-interactive and write-only to the locked copy (create permissions only, no read or delete rights); the pull account on production SHALL be restricted to read-only access to the designated watched trees, with no shell, no port forwarding, and no access outside its chroot.

### P-4 — Privileged access hardening

Every administrative console login in the project scope SHALL require multi-factor authentication. (Just-in-time elevation is not available on Azure for Students and is recorded as a limitation.)

### P-5 — Detection and response

**P-5a (thresholds).** An alert SHALL fire when more than 200 files change within 10 minutes on any watched tree; when any deletion of locked recovery data is attempted; when any connection from production toward the backup zone is dropped; and when the backup identity is used outside the backup zone.

**P-5b (delivery).** Every alert SHALL be delivered to mgmt-01 within 120 seconds, with its policy ID in the title and the policy clause text verbatim in the body.

**P-5c (fail-safe).** On a tripped mass-change threshold the affected backup job SHALL abort and quarantine, with at least 2 clean generations retained; loss of the on-host sensor (heartbeat or poll continuity) SHALL be treated as a detection event of equal weight.

### P-6 — Recovery assurance

A restore from the locked copy to a clean, isolated restore host SHALL complete within a recovery time objective of 30 minutes, with a recovery point objective of 24 hours, evidenced by a timed drill whose timestamps and checksum verification against the anchored baseline are recorded.

### P-7 — Audit and evidence

Every control SHALL produce committed evidence (logs, alerts, test outputs) sufficient to demonstrate enforcement of P-1 through P-6; each evidence artifact SHALL be registered with a unique identifier and commit hash.

---

## 3. Implementasi Kontrol per Zona & Kebijakan

### 3.1 Zona Firewall (`fw-01`, `P-1`)
- **Transit UDR Inline & *Named Sets*:** Seluruh subnet produksi (`10.11.10.0/24`, `10.11.20.0/24`), backup (`10.12.30.0/24`), dan manajemen (`10.11.90.0/24`, `10.12.90.0/24`) mengarahkan trafik antar-zona melalui UDR menuju `fw-01` (`10.11.99.5`) dengan *NIC IP forwarding*, `net.ipv4.ip_forward=1`, dan aturan eksplisit `nsg-edge` allow-transit (`D-12`) `[E-01]` `[E-02]`.
- **Kebijakan *Default-Drop* & Pencatatan Penolakan:** `/etc/lab/fw/nftables.conf` menerapkan kebijakan bawaan `drop`, mengizinkan `ct state established,related`, mengizinkan penarikan `bkup-01 → prod:22`, komunikasi aplikasi `app-01 → db-01:5432` (`D-13`), dan akses admin `mgmt-01`, sembari memblokir serta mencatat setiap koneksi `prod → bkup` dengan prefiks `fw PROD->BKUP DENY ` `[E-03]` `[E-14]`. Port 873 (`rsync`) dihapus total dan terbukti *timeout* `[E-03]`.

### 3.2 Zona Produksi (`app-01`, `db-01`, `P-1`, `P-3`)
- **Nol Jejak Backup:** VM produksi hanya memasang `openssh-server` standar—tanpa `restic`, tanpa `rsync`, tanpa kredensial backup, dan tanpa aliran keluar menuju `bkup-01`.
- **Akun *Forced-Command* Terbatas:** `mgmt-01` menarik metadata file melalui akun khusus `rrb-listing` yang dikunci ke `services/evaluator/listing-shell` (hanya menerima permintaan literal `listing` untuk 321 file `/srv/pubfiles` dan menolak perintah lain seperti `id`), sedangkan `bkup-01` menarik data lewat akun `internal-sftp` ter-chroot secara *read-only*.
- **Baseline Terjangkar (*Anchored Baseline*):** Manifes SHA-256 Act-0 untuk `/srv/pubfiles` (321 file decoy, 28.890 byte) disimpan di luar produksi pada `bkup-01` (`/var/lib/rrb/baselines/app-01.sha256`) serta dikomit ke repo (`evidence/act0-baseline/pubfiles.sha256` dan `dbdumps.sha256`) `[E-08]`.

### 3.3 Zona Backup (`bkup-01` & `strrbhub/worm-backups`, `P-2`, `P-3`, `P-5c`)
- **Penarikan *Read-Only* & `restic` *Append-Only*:** `bkup-01` me-mount `/mnt/pull/app-01` dan `/mnt/pull/db-01` secara *read-only* lewat `sshfs` (berjalan di *foreground* `-f` di bawah systemd, `2aefff9`) dengan pemeriksaan *fail-closed* `mountpoint -q`, lalu mencadangkan ke `/srv/restic/prod-01` dan `/srv/restic/db-01` menggunakan `restic 0.16.4` (`apt-mark hold`). Operasi `forget`/`prune` dinonaktifkan selama jendela demo. Sebagaimana dicatat pada `E-20`, terdapat interval snapshot `app-01` kosong sehingga jumlah generasi saja tidak cukup membuktikan keutuhan isi. Kata sandi repositori disimpan di `/etc/restic/*.pwd` (`root 0400`) dengan *escrow* tercetak di luar repo.
- **Penyimpanan WORM Terkunci Tingkat Versi (`D-16`) & Managed Identity (`D-18`):** `worm-copy.service` + `worm-copy.timer` menjalankan `restic check` terlebih dahulu lalu mereplikasi blob beserta `_meta/logs/*.json` ke `strrbhub/worm-backups` menggunakan Managed Identity `bkup-01` (`Storage Blob Data Contributor`). Akses *shared-key* dinonaktifkan dan firewall storage bersifat *default-deny* (hanya mengizinkan `snet-mgmt` dan `snet-backup` peer) `[E-05]` `[E-09]`. Validasi *scratch* membuktikan retensi versi atas penimpaan (`HTTP 201`) dan *marker-delete* (`HTTP 202`) `[E-04]`; penguncian permanen dilakukan pada 16 Desember 2026 hingga 15 Januari 2027 dengan penolakan hapus **HTTP 409 `BlobImmutableDueToPolicy`** terverifikasi live `[E-06]` `[E-07]`.
- **Penghentian *Fail-Safe* Dua-Host (`P-5c`):** Layanan `restic-backup.service` dan `worm-copy.service` memeriksa `/srv/agent/ABORT` saat *pre-flight* maupun *between-batches* (kode keluar `3`). Saat alert aktif, `mgmt-01` memanggil penerima SSH *forced-command* (nol `NOPASSWD` sudoers) untuk menulis `/srv/agent/ABORT` di `app-01` dan `bkup-01` serta menjalankan `systemctl stop/mask restic-backup.service` `[E-12]`.

### 3.4 Zona Manajemen & Pemulihan (`mgmt-01`, `restore-01`, `P-4`, `P-5a`, `P-5b`, `P-6`)
- **Deteksi *Out-of-Band*, Poller, & Verifikasi Integritas:** `evaluator.service` (berjalan sebagai akun non-login `rrb-m3`) menarik *diff* penuh setiap ≤30 detik pada `app-01` maupun `db-01` sebagai otoritas vonis S1 tunggal `[E-11]` (`549e1df`). `poller-fwjournald.timer` menarik log drop kernel `fw-01` dengan deduplikasi kursor `[E-14]`, sementara `poller-azactivity.timer` mengkueri Azure Log Analytics (`StorageBlobLogs`) menggunakan Managed Identity `mgmt-01` untuk menangkap penolakan `DeleteBlob` `[E-13]`. Pasca-insiden `E-20`, verifikasi integritas isi snapshot otomatis (`7ce3963`) ditambahkan agar *freshness* snapshot tidak lagi menyamarkan direktori kosong `[E-21]`.
- **Dashboard & Sinkronisasi Kebijakan Verbatim (`P-5b`):** `dash/puller.py` memvalidasi record lokal untuk Flask JSON API loopback pada `:8443`, sedangkan Grafana 13.4.0 pada `:3000` berfungsi sebagai dashboard utama (`D-20`). Plugin Infinity membandingkan string alert dan kebijakan di sisi server (*server-side*)—sebuah deviasi terencana dari rancangan awal perbandingan `MATCH` di sisi browser. `tools/policy_sync.py --check` memastikan kesesuaian teks kebijakan (`0 drift` `[E-19]`).
- **Pemulihan Terisolasi (`P-6`):** `restore-01` (`10.12.90.10`) dideallocate di luar sesi drill dan melakukan pemulihan berdasarkan ID versi immutabel dari `strrbhub/worm-backups`, menghasilkan aliran event `restore/1` (`[E-15]`: *warm VM*, 321/321 checksum baseline cocok). Eksekusi playbook rebuild `E-17` yang berhasil memakan waktu 10m35s setelah provisi dan percobaan sebelumnya.

---

## 4. Matriks Keterlacakan (*Traceability Matrix*, `P-1`…`P-7`)

Disinkronkan dengan `evidence/E-REGISTER.md` dalam format 5 kolom sesuai *master plan*:

| Kebijakan | Kontrol | Pengujian | Alert | Bukti |
|-----------|---------|-----------|-------|-------|
| **P-1** — Isolasi backup & asimetri kredensial | `sshfs` *pull-only* port 22; `fw-01` UDR + `nftables` *named-set drop*; nol aliran inisiasi prod; port 873 dihapus | `T-P1-udr-transit`, `T-P1-pull-only`, `T-P1-fw-drop` | `P-5a` `fw-drop` | `[E-01]`, `[E-02]`, `[E-03]`, `[E-14]` |
| **P-2** — Immutabilitas & retensi | Azure Blob `strrbhub/worm-backups` *version-level WORM* terkunci 30 hari (`D-16`); `restic` *append-only* | `T-P2-worm`, `test_snapshots_schema.py` | `P-5a` `blob-delete-attempt` | `[E-04]`, `[E-05]`, `[E-06]`, `[E-07]`, `[E-09]`, `[E-13]` |
| **P-3** — Identitas backup *least-privilege* | Managed Identity (`D-18`) + *shared-key* nonaktif + firewall storage *default-deny*; `internal-sftp` ter-chroot RO; artefak uji `sp=c` | `T-P3-leastpriv`, `tools/sas_check.sh` | `P-5a` `credential-abuse` *(fixture; emitter backlog M3)* | `[E-05]`, `[E-06]`, `[E-07]`, `[E-14]` |
| **P-4** — Penguatan akses istimewa | Penegakan MFA jalur akses admin (Azure, SSH, Grafana) masih memerlukan verifikasi menyeluruh; MFA SSH sempat di-*rollback* | Verifikasi jalur akses & audit MFA (`evidence/mfa-audit.md`) | N/A (preventif) | `[E-10]` *(verifikasi jalur akses berlanjut)* |
| **P-5a** — Ambang deteksi | Evaluator `mgmt-01` *diff* penuh ≤30 dtk (>200 file/10 mnt); poller `fw-journald` & Log Analytics | `test_m3_pull.py`, `test_poller_azactivity.py`, `test_deny_alerts.py`, drill live S1/S2/S4 | `mass-change`, `blob-delete-attempt`, `fw-drop`, `credential-abuse` | `[E-11]`, `[E-13]`, `[E-14]`, `[E-21]` |
| **P-5b** — Pengiriman alert & teks verbatim | Sumber tunggal `lib/policy_render.py` + `policies/alert_policy.txt`; `policy_sync`; perbandingan sisi server Grafana (`D-20`); ≤120 dtk | `test_policy_render.py`, `test_policy_sync.py` | Seluruh record `alert/1` | `[E-11]`, `[E-19]` |
| **P-5c** — Penghentian *fail-safe* & karantina | Flag `/srv/agent/ABORT` dua-host (*pre-flight* + *between-batches* `rc=3`) + `systemctl mask`; ≥2 generasi bersih dipertahankan | `test_abort_gate.py`, drill abort dua-host live | `sensor-offline`, `sensor-suppressed` | `[E-09]`, `[E-12]`, `[E-21]` |
| **P-6** — Jaminan pemulihan | `restore-01` terisolasi di `snet-mgmt` memulihkan via ID versi WORM; aliran RTO `restore/1` + cek SHA-256 + rebuild `bkup-01` + cek integritas snapshot | `test_restore_events.py`, drill S3, rebuild `bkup-01`, drill siklus penuh | N/A (`restore/1` + event integritas `7ce3963`) | `[E-08]`, `[E-15]`, `[E-17]`, `[E-20]`, `[E-21]` |
| **P-7** — Audit & bukti | Artefak JSONL/log dikomit dan didaftarkan di `evidence/E-REGISTER.md` beserta ID unik dan hash komit | `test_alert_record_schema.py`, audit gerbang G0–G6 (168+ tes lulus) | Seluruh `alert/1` + `deny/1` | `[E-01]`–`[E-21]` |

---

## 5. Hasil Demo Skenario S1–S4 & Waktu Eksekusi

Demo mengikuti satu alur kronologis terpadu (*"one bad afternoon, told in order"*, skrip pada `demo/script.md`). Ringkasan hasil uji langsung (*live*) di Azure hingga 17 Desember 2026:

| Skenario / Kartu | Act | Pemicu yang Dijalankan | Hasil Terukur & Waktu | Kebijakan & Status | Bukti |
|------------------|-----|------------------------|-----------------------|--------------------|-------|
| **S1 — Ransomware pada `app-01`** | Act 1 | `tools/cryptlock_lite.py --max-files 250` (`06:37:08Z`) pada `/srv/pubfiles` (321 file, `/etc/hosts` utuh) + drill siklus penuh `E-21` | Alert `mass-change` terbit pada `06:37:21.25Z` (**latensi 13,1 dtk**, 0 drift); `/srv/agent/ABORT` dibuat di `app-01` & `bkup-01`, `restic-backup.service` di-mask; abort *between-batches* (`rc=3`) menjaga `db-01` pada 27 snapshot (jumlah snapshot saja tidak membuktikan isi). Drill otomatis penuh `E-21` mendeteksi dalam **~35 dtk**, pulih dari `65e093db`, dan lulus cek integritas **321/321**. | `P-5a`, `P-5b` (≤120 dtk), `P-5c` (≥2 generasi) — **LULUS** | `[E-09]`, `[E-11]`, `[E-12]`, `[E-21]` |
| **S2 — Hapus Backup (WORM)** | Act 2 | Uji timpa/hapus *scratch* (`E-04`); upacara penguncian ARM (`07:49Z`, `E-06`); uji pasca-kunci `T-P2-worm` dari MSI `bkup-01` (`16:00Z`, `E-07`); alert `DeleteBlob` via Log Analytics (`E-13`) | `worm-backups` terkunci hingga 15 Januari 2027 (`E-06`); `T-P2-worm` lulus (`E-07`: unggah OK, timpa mempertahankan versi lama immutabel, hapus ditolak **HTTP 409** `RequestId ae3736cb`); Log Analytics menerbitkan alert `blob-delete-attempt` (`E-13`). | `P-2`, `P-5a`, `P-5b` — **LULUS (WORM Terkunci & Alert Aktif)** | `[E-04]`, `[E-05]`, `[E-06]`, `[E-07]`, `[E-13]` |
| **S4 — Penyalahgunaan Akun & Jaringan Backup** | Act 3 | Percobaan SSH `app-01 → bkup-01:22` (`06:35:13Z`); uji port `bkup-01 → app:873` | `fw-01` menjatuhkan `app-01 → bkup-01:22` (*deny counter* bertambah); `poller-fwjournald` menulis `deny/1` pada `06:35:44Z` (**31 dtk**); alert `fw-drop` verbatim `P-5a` terbit pada `06:35:51.65Z` (**38,7 dtk ujung-ke-ujung**); port 873 *timeout* (`E-03`). | `P-1`, `P-3`, `P-5a`, `P-5b` (≤120 dtk) — **LULUS (fw-drop)** | `[E-03]`, `[E-14]` |
| **S3 — Drill Pemulihan Terukur** | Act 4 | *Warm-VM restore* di `restore-01` (`E-15`: cutoff `12:05Z`, 45 blob WORM) + drill bangun ulang `bkup-01` (`E-17`: 98 versi blob immutabel) | *Warm-VM S3* memulihkan `c14422b81048` dan memverifikasi **321/321 (100%) checksum SHA-256** (`4 dtk` waktu skrip, di luar *cold-boot*, `E-15`). Eksekusi playbook rebuild yang berhasil memakan waktu **10m35s** setelah provisi dan percobaan gagal sebelumnya dengan **kecocokan baseline 100%** pada kedua direktori (`E-17`); total waktu pemulihan sejak penghapusan VM lebih panjang. | `P-6` — **Warm-VM terverifikasi; waktu pemulihan penuh dari nol belum ditetapkan** | `[E-08]`, `[E-15]`, `[E-17]` |

---

## 6. Register Bukti (`E-01`…`E-21`)

Disinkronkan dari `evidence/E-REGISTER.md`.

> **Catatan penomoran:** Setelah rebase 16 Desember 2026 ke `main`, bukti transit M1 menempati `E-01`/`E-02`, sedangkan artefak pembekuan kebijakan & `policy_sync` milik M5 berstatus kanonik **`E-19`** (komit pra-rebase `1588e11`/`efb2ffd` tetap menyimpan tag asli di riwayat git).

| ID | Waktu (UTC) | Ringkasan Artefak Bukti | Kebijakan | Act / Kartu | Referensi / Komit |
|----|-------------|-------------------------|-----------|-------------|-------------------|
| **E-01** | `2026-12-13T04:05Z` | Bukti transit G1: `app-01→db-01:5432` RST lewat `fw-01` + `app-01→db-01:22` *timeout* (`nft` policy drop) | `P-1` | Act 0 | M1 (`main`) |
| **E-02** | `2026-12-13T04:20Z` | `T-P1-udr-transit` HIJAU: UDR aktif pada `snet-app`/`snet-db`/`snet-backup`, `fw-01` NIC IP forwarding aktif | `P-1` | Act 0 | M1 (`main`) |
| **E-03** | `2026-12-13T13:40Z` | Bukti transit lintas-langganan: `mgmt→app:22` terbuka, `app→bkup:22` ditolak (4 paket tercatat), `bkup→prod:22` terbuka, `bkup→app:873` *timeout* | `P-1` | Act 0 / S4 | M1 (`main`) |
| **E-04** | `2026-12-13T14:45Z` | Validasi *scratch* WORM (`scratch`/`scratch2` di `strrbhub`): *version-level immutability* menjaga seluruh versi lama atas timpa (`201`) & hapus (`202`) | `P-2` | Rehearsal S2 | M1/M2 (`main`) |
| **E-05** | `2026-12-13T14:50Z` | Container produksi `worm-backups` aktif: WORM tingkat versi + retensi 30 hari, firewall storage *default-deny*, *shared-key* nonaktif, Managed Identity terbatas | `P-2`, `P-3` | Act 0 / S2 | M1/M2 (`main`) |
| **E-06** | `2026-12-16T07:49Z` | Penguncian permanen WORM 30 hari (`Unlocked→Locked`, hingga 2027-01-15, disaksikan M3 `@umarhyl` — dicatat jujur); pemendekan retensi ditolak; hapus ditolak HTTP 409 `BlobImmutableDueToPolicy` (`RequestId 07a07fee`) | `P-2` | Act 2 / S2 | `1531dec` / `ba79f51` |
| **E-07** | `2026-12-16T16:00Z` | Uji pasca-penguncian `T-P2-worm` dari MSI `bkup-01`: unggah OK, timpa menjaga versi lama immutabel, hapus DITOLAK HTTP 409 (`RequestId ae3736cb`). Log lengkap: `evidence/E-07-worm-postlock.md` | `P-2` | Act 2 / S2 | `main` (`E-07-worm-postlock.md`) |
| **E-08** | `2026-12-15T07:01Z` | Manifes baseline SHA-256 Act-0: `/var/lib/rrb/baselines/app-01.sha256` (321 file decoy) + `evidence/act0-baseline/pubfiles.sha256` & `dbdumps.sha256` (3 dump) | `P-6` | Act 0, Act 4 / S3 | `b58cb23` / `ba79f51` |
| **E-09** | `2026-12-16T07:01Z` | `restic snapshots` menampilkan 27+ generasi (`prod-01` & `db-01`); `worm-copy.service` aktif via Managed Identity (`D-18`), 80 blob terunggah. **Amandemen 17 Des (`E-20`):** snapshot pra-serangan utuh; jendela 16 Des 07:00–17 Des 07:00 terdampak *stale bind mount* (telah dipulihkan). | `P-2`, `P-5c` | Act 0, Act 1, Act 4 | `187cdbb` / `34beccf` |
| **E-10** | `2026-12-16` / `17` | Audit MFA administratif (`evidence/mfa-audit.md`): verifikasi jalur akses Azure, SSH (MFA sempat di-*rollback*), dan Grafana dicatat secara transparan | `P-4` | G2 | `46c8d88` (`m5-docs`) |
| **E-11** | `2026-12-16T06:37Z` | Deteksi S1 live: `cryptlock_lite.py --max-files 250` (12/12 uji cakupan & 3/3 *kill-switch* lulus) → alert `mass-change` dalam **13,1 dtk** (≤120 dtk, verbatim `P-5a`, 0 drift) | `P-5a`, `P-5b` | Act 1 / S1 | `b563b3e` / `9a5acfe` |
| **E-12** | `2026-12-16T07:02Z` | Bukti abort dua-host & *between-batches* live: `/srv/agent/ABORT` di `app-01` & `bkup-01`, `restic-backup.service` di-mask & nonaktif, kode keluar `rc=3`, `db-01` utuh 27 snapshot, nol `NOPASSWD` sudoers | `P-5c` | Act 1 / S1 | `c31cfe7` / `6b22535` |
| **E-13** | `2026-12-16T05:51Z` | Poller Log Analytics `poller-azactivity.timer` menangkap penolakan `DeleteBlob` (`b383785b-601e-0013-3d1c-8de573000000`) → alert `blob-delete-attempt` (penolakan WORM 409 tercatat pada `E-06`/`E-07`) | `P-2`, `P-5a` | Act 2 / S2 | `8a20b56` / `9a5acfe` |
| **E-14** | `2026-12-16T06:35Z` | Drop firewall S4 live: `app-01→bkup-01:22` diblokir → `deny/1` (31 dtk) → alert `fw-drop` verbatim `P-5a` dalam **38,7 dtk** ujung-ke-ujung (≤120 dtk) | `P-1`, `P-5a` | Act 3 / S4 | `9a5acfe` |
| **E-15** | `2026-12-16T12:39Z` | Drill *warm-VM* S3 di `restore-01`: rekonstruksi 45 blob WORM (*cutoff* `12:05Z`), `restic check` lulus, pulihkan `c14422b81048`, **321/321 checksum baseline cocok** (`4 dtk` waktu skrip; `evidence/m4-restore-20261216.jsonl`) | `P-6` | Act 4 / S3 | `cbc6e00` |
| **E-16** | `2026-12-16` / `17` | Implementasi dashboard Grafana 13.4.0 + Flask JSON API (`:8443`), perbandingan kebijakan sisi server (`D-20`), dan verifikasi `policy_sync --check` | `P-5b`, `P-7` | Act 0–5 | `549e1df` / `9844f4c` |
| **E-17** | `2026-12-17T05:38Z` | Drill kehancuran & bangun ulang `bkup-01`: VM+disk dihapus, dibangun ulang murni dari WORM (98 versi blob immutabel, sandi *escrow*); `restic check` lulus kedua repo; **kecocokan baseline 100%; playbook sukses 10m35s** (di luar provisi & percobaan awal); 3 bug nyata diperbaiki TDD (168/168 lulus). Log: `evidence/E-17-bkup-rebuild-drill.md` | `P-6`, `P-7` | Ops / D4 | `9c0ed6d` |
| **E-19** | `2026-12-14` / `2026-12-16` | Pembekuan `policies/policy.md` + `policies/alert_policy.txt` (7 entri verbatim, identik byte-per-byte dengan `f033d50`) + *golden fixtures* seluruh 7 tipe alert + `tools/policy_sync.py --check` (`0 drift`) | `P-5b`, `P-7` | Act 0 / G0–G1 | `8740d64` (`de408a7`, `7acf453`) |
| **E-20** | `2026-12-17T07:09Z` | Insiden kegagalan backup senyap (SELESAI): *stale bind mount* di `app-01` menyebabkan snapshot kosong 16 Des 07:00–17 Des 07:00 (*freshness ≠ content*); data pra-serangan & WORM aman; dipulihkan dari `fa4b784e`, backup baru `3dcb6f78` (333 entri) terverifikasi, verifikator integritas ditambahkan (`7ce3963`). Log: `evidence/E-20-silent-backup-failure.md` | `P-6`, `P-7` | Ops / validasi pasca-rebuild | `34beccf` / `7ce3963` |
| **E-21** | `2026-12-17T09:23Z` | Siklus drill otomatis penuh pertama (`tools/drills/drill-full-cycle.sh`, *dual-tree*): 250 file terenkripsi → deteksi **~35 dtk** → abort → pulih dari `65e093db` → backup baru `f01c35df` (333 entri) → WORM `rc=0` → lapisan integritas PR #32 terverifikasi **321/321** di dashboard. Log: `evidence/E-21-full-drill-cycle.md` | `P-5a`, `P-6`, `P-7` | Rehearsal Act 1 / otomasi drill | `94a7926` (`012766f`) |

---

## 7. Catatan Biaya (*Cost Ledger*) & Disiplin Operasi

### 7.1 Catatan Biaya Azure for Students (`ops/cost-ledger.csv`)

Rashomon berjalan di atas kredit Azure for Students (USD 100/anggota; target biaya ≤USD 15/anggota). Karena Azure tetap menagih VM yang dimatikan dari dalam OS jika tidak **dideallocate**, pengeluaran harian dicatat pada `ops/cost-ledger.csv`:

| Tanggal | Estimasi Biaya (USD) | Jam-VM | VM Aktif | Catatan Operasional |
|---------|----------------------|--------|----------|---------------------|
| `2026-12-10` | `$0.60` | 12 | 2 | Pembangunan infrastruktur G1: `fw-01` + `app-01` (`B2ats` *free-tier*, `B2s` berbayar) |
| `2026-12-11` | `$0.70` | 24 | 2 | VM dibiarkan aktif saat kuota tertahan (**pelajaran dicatat:** seharusnya langsung dideallocate) |
| `2026-12-12` | `$0.70` | 24 | 2 | VM tetap aktif saat tim menyelesaikan solusi *split-subscription* (`D-11`) |
| `2026-12-13` | `$2.00` | 42 | 5 | Pembangunan penuh D1–D2: `db`/`bkup`/`mgmt` aktif ~10 jam + `app-01` (~`$0.048`/jam); snapshot & storage ~`$0.02` |
| `2026-12-14` | `~$0.50` | 10 | 5 | Operasi berbasis sesi dengan deallocation wajib setelah selesai |
| **Subtotal Tercatat** | **`~$4.50`** | **112** | — | Sangat jauh di bawah batas kredit Azure for Students |

### 7.2 Disiplin Operasi, Drill Rebuild (`E-17`), & Penanganan Insiden (`E-20`)

- **Disiplin Deallocation (`ops/stop-all.sh`):** Seluruh VM dihentikan melalui `az vm deallocate` (`ops/stop-all.sh` atau Azure Portal/CLI) di akhir setiap sesi kerja—bukan `shutdown` OS yang tetap menagih komputasi. `restore-01` selalu dideallocate di luar sesi drill S3.
- **Batasan Ansible (`D-10`):** Ansible berjalan *agentless* lewat SSH dari `mgmt-01` (bersih terhadap `P-1`) khusus untuk *bootstrap*, konfigurasi, *reset* antar-rehearsal, dan drill bangun ulang `bkup-01`—**tidak pernah** dipakai untuk menjalankan Act 1–4 demo live. Setiap playbook memiliki panduan manual cadangan di `docs/runbook.md`.
- **Drill Kehancuran & Bangun Ulang `bkup-01` (`E-17`):** Pada 17 Desember 2026, VM beserta disk `bkup-01` dihapus total lalu dibangun ulang dari nol hanya bermodalkan repo git, sandi *escrow* tercetak, dan 98 versi blob immutabel dari `strrbhub/worm-backups`. Kedua repositori (`prod-01` dan `db-01`) lulus `restic check` dengan **kecocokan baseline 100%**; eksekusi playbook yang berhasil memakan waktu **10 menit 35 detik** setelah provisi dan percobaan gagal sebelumnya (sehingga bukan total waktu pemulihan dari nol). Drill ini mengungkap tiga bug nyata infrastruktur (`sshfs` ter-daemonize di bawah cgroup systemd, asumsi apt-mirror pada `bkup-01` tanpa egress, dan rantai peran identitas), seluruhnya diperbaiki dengan pendekatan TDD (`2aefff9`, `a3ce073`, `9314ced`; 168/168 tes hijau).
- **Penanganan Insiden Kegagalan Backup Senyap (`E-20`, SELESAI):** Validasi pasca-rebuild menemukan *stale bind mount* di `app-01` (sisa pembersihan pasca-serangan 16 Des) yang membuat snapshot 16 Des 07:00–17 Des 07:00 berisi direktori kosong—membuktikan bahwa ***backup freshness ≠ backup content***. Data pra-serangan dan salinan WORM tidak terdampak; direktori dipulihkan dari `fa4b784e`, snapshot penuh baru (`3dcb6f78`, 333 entri) diverifikasi, dan M3 menambahkan verifikasi integritas snapshot otomatis (`7ce3963`) yang langsung lulus pada drill `E-21`.

---

## 8. Batasan Sistem, Trade-Off, & Catatan Deviasi

### 8.1 Batasan Ruang Lingkup & Kendala Azure (Terencana)

- **Ransomware *low-and-slow* di bawah ambang batas:** Deteksi (`P-5a`) aktif pada perubahan >200 file dalam jendela geser 10 menit. Penyerang lambat di bawah laju tersebut tidak memicu ambang batas; ini merupakan *trade-off* yang diterima guna menjaga *false positive* mendekati nol tanpa SIEM penuh.
- **Keterbatasan ambang batas direktori DB (`D-21`, `E-21`):** Direktori pantauan DB hanya berisi tiga file dump; meskipun ketiganya diubah sekaligus, jumlahnya tetap berada di bawah ambang >200 file sehingga tidak memicu abort otomatis. Kedua direktori tetap dipantau dan pemulihannya terverifikasi, namun hal ini tidak setara dengan deteksi serangan DB.
- **RPO 24 jam (non-CDP):** Pencadangan dilakukan melalui penarikan terjadwal, bukan *continuous data protection* (`P-6`).
- **Tanpa elevasi PIM/JIT pada Azure for Students (`P-4`):** Langganan mahasiswa tidak menyertakan Entra ID P2 (PIM) maupun Defender for Cloud JIT. Penegakan MFA lintas jalur akses administratif (Azure, SSH, Grafana) masih memerlukan verifikasi menyeluruh (`E-10`); saat ini SSH menggunakan autentikasi berbasis kunci.
- **`fw-01` Single-NIC (`D-12`):** VM Azure seri-B membatasi 1 NIC per VM, sehingga batas zona ditegakkan melalui *nftables named sets* (`ip saddr` / `ip daddr`), UDR simetris, dan aturan transit `nsg-edge`.
- **Topologi *Split-Subscription Hub-Spoke* (`D-11`, `D-14`):** Kuota 6 vCPU per langganan mahasiswa diatasi dengan membagi `fw/app/db` (Hub) dan `bkup/mgmt/restore` (Peer) tanpa menghilangkan firewall inline `fw-01`.
- **Semantik Pemulihan WORM Tingkat Versi (`D-16`):** Karena *version-level immutability* masih memungkinkan pemindahan penunjuk `latest` sembari tetap melindungi seluruh versi lama, proses pemulihan wajib memilih **ID versi immutabel** secara eksplisit.
- **Pelebaran Sementara NSG Bastion Selama Sprint (`D-17`):** Aturan `allow-ssh-admin` pada `nsg-peer-edge` sempat dilebarkan ke `*` selama sprint akibat perubahan IP dinamis anggota (dimitigasi SSH khusus kunci pada port 22), dengan tenggat pengembalian ke daftar IP `/32` per admin sebelum pembekuan demo.

### 8.2 Catatan Jujur Deviasi terhadap Kebijakan Terkunci

Deviasi teknis terhadap rancangan/redaksi literal klausul terkunci dicatat secara transparan beserta mitigasi dan dasar empirisnya:

1. **P-2 — *"locked before first upload"*:** Urutan aktual adalah validasi *scratch* terlebih dahulu (`E-04`, membuktikan retensi versi atas timpa & hapus sebelum data nyata ada), dilanjutkan unggahan `worm-copy` nyata (`E-09`, `07:01 UTC`), lalu upacara penguncian permanen (`E-06`, `07:49 UTC`). Terdapat jendela 48 menit saat data nyata berada di container sebelum kunci permanen diaktifkan. **Mitigasi:** firewall storage bersifat *default-deny* (hanya dua subnet peer), *shared-key* nonaktif, dan seluruh skenario kegagalan telah diuji di *scratch* sebelum data nyata diunggah.
2. **P-3 — *"create-only, no read or delete rights"*:** Proses `worm-copy` diautentikasi melalui Managed Identity `bkup-01` (`Storage Blob Data Contributor`, terbatas pada satu akun penyimpanan) alih-alih SAS `sp=c`. **Dasar empiris (`D-18`):** pemeriksaan awal (*preflight*) `azcopy` memerlukan hak baca yang tidak dimiliki `sp=c` (gagal dengan `AuthorizationPermissionMismatch`). **Mitigasi:** kebijakan WORM terkunci (`E-06`, `E-07`) menolak setiap operasi hapus dengan **HTTP 409 `BlobImmutableDueToPolicy`** pada lapisan *control plane* yang lebih kuat daripada hak akses identitas; SAS `sp=c` tetap dipertahankan sebagai artefak uji `sas_check.sh`.
3. **P-5b / `D-20` — Perbandingan `MATCH` di sisi server:** Dashboard operasional menggunakan Grafana 13.4.0 dengan plugin Infinity yang melakukan perbandingan string alert vs kebijakan di sisi server, berbeda dari rancangan awal perbandingan di sisi browser pada React.

---

## 9. Lampiran: Pemetaan MITRE ATT&CK / NIST CSF & Catatan Keselamatan `CryptLock-Lite`

### 9.1 Pemetaan Ringkas MITRE ATT&CK & NIST CSF 2.0

| Kartu Serangan / Act | Teknik MITRE ATT&CK | Kategori NIST CSF 2.0 | Kontrol Rashomon & Justifikasi Satu Kalimat |
|----------------------|---------------------|-----------------------|---------------------------------------------|
| **S2 (Act 2)** — Hapus Backup | **`T1490` — Inhibit System Recovery** | `PR.DS-10` (Integritas data), `DE.CM-09` (Pemantauan penyimpanan) | **Justifikasi:** Percobaan menghapus atau menimpa blob pemulihan secara langsung menghambat pemulihan sistem, sehingga Rashomon menegakkan Azure Blob WORM tingkat versi terkunci 30 hari (`strrbhub/worm-backups`, `E-06`/`E-07`) dan memicu alert pada setiap upaya `DeleteBlob` melalui Log Analytics (`P-2`, `P-5a`). |
| **S1 (Act 1)** — Ransomware di `app-01` | `T1486` — Data Encrypted for Impact | `DE.CM-09` (Deteksi anomali), `RS.MI-01` (Penahanan/karantina) | Evaluator *out-of-band* `mgmt-01` mendeteksi perubahan >200 file/10 menit dalam 13,1 detik (`E-11`) dan memicu `ABORT` dua-host + karantina `systemctl mask` (`E-12`) agar ≥2 generasi bersih tetap selamat (`P-5a`, `P-5c`). |
| **S4 (Act 3)** — Lateral `prod → bkup` | `T1021.004` — Remote Services: SSH | `PR.IR-01` (Segmentasi jaringan), `DE.CM-01` (Pemantauan jaringan) | `fw-01` UDR + `nftables` *default-drop* memblokir SSH yang diinisiasi produksi ke `bkup-01` dan menerbitkan alert `fw-drop` dalam 38,7 detik ujung-ke-ujung (`P-1`, `P-5a`, `E-03`, `E-14`). |
| **S4 (Act 3)** — Penyalahgunaan Kredensial | `T1078` — Valid Accounts | `PR.AA-05` (*Least privilege*), `PR.AA-03` (MFA) | Produksi tidak menyimpan kredensial backup; `bkup-01` memakai Managed Identity terbatas (`D-18`) di balik firewall *default-deny* tanpa *shared-key*, sedangkan penegakan MFA administratif masih menunggu verifikasi lintas jalur akses (`P-1`, `P-3`, `P-4`). |
| **S3 (Act 4)** — Drill Pemulihan Terukur | *(Penanggulangan `T1486` / `T1490`)* | `RC.RP-01`, `RC.RP-03` (Eksekusi & verifikasi pemulihan) | `restore-01` yang terisolasi memulihkan berdasarkan ID versi immutabel dan memverifikasi kecocokan SHA-256 100% terhadap baseline Act-0 (`P-6`, `E-08`, `E-15`, `E-17`). |

### 9.2 Ringkasan Catatan Keselamatan `CryptLock-Lite`

Dokumen keselamatan lengkap tersedia di `docs/cryptlock-safety-note.md`. `tools/cryptlock_lite.py` (~120 baris) adalah simulator ransomware kelas yang disetujui khusus untuk Act 1 (S1):

- **Penguncian cakupan keras (*hard scope pinning*):** `ALLOWED_ROOT = Path("/srv/pubfiles")` dikunci permanen di kode dan tidak dapat diubah lewat CLI; *symlink* dilewati (`followlinks=False`) dan setiap path diverifikasi dengan `resolve().relative_to(ALLOWED_ROOT)` sehingga `/`, `/etc`, `/home`, dan `/srv/agent` tidak dapat dijangkau (12/12 tes cakupan lulus di `tests/test_cryptlock_scope.py` `[E-11]`).
- **Tiga *kill switch* berlapis:** Diperiksa sebelum mulai dan sebelum setiap file dienkripsi (3/3 tes lulus): (1) keberadaan file `/srv/pubfiles/STOP` langsung menghentikan eksekusi; (2) batas waktu keras `MAX_RUNTIME_S = 30.0` detik; (3) batas jumlah file keras `MAX_FILES = 500` file (argumen CLI hanya boleh menurunkan batas, tidak pernah menaikkannya).
- **Perilaku jujur & fitur yang sengaja ditiadakan:** Mengenkripsi file decoy sintetis dengan AES-256-GCM (`*.cryptlock`) dan menulis `README_DEMO.txt` (*SANCTIONED CLASS-PROJECT DEMO STRAIN*). Sengaja **tidak memiliki persistensi**, **tidak memiliki modul jaringan/C2**, **tidak memiliki pergerakan lateral**, dan **tidak memiliki anti-analisis**; hanya disalin sementara ke `/tmp/` saat drill terkoordinasi lalu segera dihapus.
