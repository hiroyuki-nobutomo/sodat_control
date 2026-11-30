# Sensor SFC v2 Installation & Operation Guide

Welcome to the unified Sensor SFC deployment system. We have simplified the process into a clear, numbered workflow.

---

## ⚡ Web Quick Start (Recommended)

The easiest way to provision a new device is the **web setup page**, which walks you through making one microSD card. After you insert it into the Pi and power on, everything (install, service-account key, device-id from hostname, systemd service) happens automatically.

👉 **Open the web setup:** https://sodat-control.vercel.app/

The page is a 4-step wizard:
1. Install Raspberry Pi Imager (one-time, on your PC).
2. Flash Raspberry Pi OS (64-bit) to a microSD with hostname `sNN` (SFC) or `aNN` (API building), Wi-Fi, and your SSH user — all done inside Pi Imager's customisation panel. (Lite 64-bit also works.)
3. Enter the Pi Imager username + pick sensors, then append the snippet to the SD card. The page fetches `/api/firstrun`, which injects the project's `service_account.json` (stored as a Vercel env var, not on researcher PCs) into a cloud-init YAML snippet, and appends it to `bootfs/user-data` via the File System Access API (📂) — or via copy / download as fallbacks for older browsers. (Requires Raspberry Pi Imager v2.0+, which writes cloud-init `user-data` instead of the legacy `firstrun.sh`.)
4. Eject the SD card, insert it into the Pi, power on — done.

The `device_id` (`S01`, `S02`, ...) is auto-derived from the hostname you set in Pi Imager, so there's no per-device config edit.

> 🛠️ **One-time project setup (do this once for the whole study, not per device):**
>
> 1. In Google Cloud Console, create a Service Account, then generate a JSON key.
> 2. Note its email (`xxx@xxx.iam.gserviceaccount.com`).
> 3. **Create a Shared Drive** in Google Workspace (left sidebar of drive.google.com → "Shared drives" → "+ New"). A regular My Drive folder will *not* work — Service Accounts have no personal storage quota, so any image/log upload into a My Drive folder fails with `403 storageQuotaExceeded`. The Shared Drive's own quota is what gets used. Inside the Shared Drive create two folders (e.g. `DATA/` and `Images/`) and one master spreadsheet with **`All`** and **`Images`** tabs (every device appends long-form rows into the same file). Copy each folder's ID and the spreadsheet's ID and paste them into `config.yaml.template`'s `data_folder_id`, `images_folder_id`, and `spreadsheet_id`.
> 4. **Add the Service Account email to that Shared Drive as Content Manager** (Shared Drive → Manage members → paste the SA email, set role to "Content manager"). Editor is not enough for nested folder creation.
> 5. In the Vercel dashboard for this repo, add the following Environment Variables (**Project Settings → Environment Variables**, apply to Production + Preview):
>    - `SODAT_SERVICE_ACCOUNT_JSON_B64` — value is the output of `base64 < service_account.json | tr -d '\n'`
>    - `SODAT_ACCESS_TOKEN` — any random string you generate (e.g. `openssl rand -hex 24`). This is the shared lab "password" that gates the `/api/firstrun` endpoint.
>    - `SODAT_SPREADSHEET_ID` — the master spreadsheet ID. The firstrun snippet injects this into each device's `config.yaml` at boot, and the dashboard reads from it. Lets you rotate the destination without redeploying the repo.
>    - `SODAT_DATA_FOLDER_ID` — Drive folder ID for per-device log uploads. Injected into `config.yaml` at first boot the same way as `SODAT_SPREADSHEET_ID`. Must point inside the Shared Drive.
>    - `SODAT_IMAGES_FOLDER_ID` — Drive folder ID for camera-capture uploads. Same handling as `SODAT_DATA_FOLDER_ID`.
>    - `SODAT_INGEST_URL` / `SODAT_INGEST_TOKEN` — (optional) Supabase ingest of sodat-matching (`https://<sodat-matching domain>/api/ingest` and the token set there as `SODAT_INGEST_TOKEN`). When set, firstrun writes both into the Pi's `config.yaml` and the Pi also writes every reading to Supabase, alongside Sheets.
>    - `SODAT_DATA_SOURCE` — (optional) `sheets` (default) or `supabase`. With `supabase`, the dashboard reads from sodat-matching's Supabase (`field_dashboard()`) instead of the spreadsheets.
>    - `SODAT_WORKLOG_SPREADSHEET_IDS` — (optional) comma-separated IDs of the TPOCast (AOItrace) work-history spreadsheets shown in the dashboard's work-history card. All listed sheets are read and merged, so each farm/device group can keep its own file. If unset, the legacy single `SODAT_WORKLOG_SPREADSHEET_ID`, then the default AOItrace sheet, is used. Share each sheet with the Service Account as Viewer; a sheet that can't be read is skipped without breaking the dashboard.
> 6. Redeploy so all env vars take effect.
> 7. Share the **guide** URL with lab members in the form:
>    `https://sodat-control.vercel.app/?token=<the-SODAT_ACCESS_TOKEN-value>`
>    Researchers land on the 4-step wizard (Pi Imager → SD flash → snippet → boot); Step 3 picks up the token from the URL automatically. Knowing this URL = ability to download a Drive-editing credential, so treat it like a password (1Password / Bitwarden / lab Slack DM, not a public channel).
> 8. Share the **dashboard** URL with lab members separately. It lives at `https://sodat-control.vercel.app/dashboard/sodat-<random>` (the random slug is the only access gate — anyone with the link can read the sensor data). The Pi setup wizard is reachable from the dashboard's "Pi セットアップ" link. Besides the sensor charts and camera strip, the dashboard shows a **work-history card** (TPOCast records, newest first; the Device filter `S01` also matches `S01-U/M/L`) and a read-only **task-list tab** (`docs/dashboard/task-list.json`, a snapshot exported from sodat-matching — regenerate it there and replace the file when the dictionary changes). The page auto-refreshes every 10 minutes.

Researchers never see the `service_account.json` file with this setup. Rotating the token = update `SODAT_ACCESS_TOKEN` in Vercel, redeploy — old links die instantly. Rotating the SA key itself = generate a new key in Cloud Console, update `SODAT_SERVICE_ACCOUNT_JSON_B64`, redeploy.

> 💡 **Why not Vercel's built-in Password Protection?** Vercel moved Password Protection to its Enterprise "Advanced Deployment Protection" tier at $150/month, which is overkill for a small research project. The token gate above is implemented in the Serverless Function itself (constant-time comparison, env-var driven), works on the free / Pro plan, and rotates instantly.

---

## 🖥️ Manual install (fallback)

If the web setup isn't available, you can still install over SSH after flashing a stock Pi OS image with Pi Imager's customisation:

```bash
ssh <username>@s01.local
curl -fsSL https://raw.githubusercontent.com/hiroyuki-nobutomo/sodat_control/main/bootstrap.sh | sudo bash
```

The installer sets up everything (drivers, I2C, services, Python environment), then asks two short questions:

1. **Device ID** — pick a code for this Pi (e.g. `S01`, `A01`). Press Enter on the other prompts to accept defaults.
2. **Run a sensor test now?** — say **Yes** to verify the hardware.

Then place the service-account key manually:

```bash
# From your PC (where service_account.json lives):
scp service_account.json <username>@s01.local:~/sensor_sfc/secrets/

# On the Pi, restart the service to pick it up:
./04_start_service.sh --stop && ./04_start_service.sh
```

---

## 🚀 Unified Workflow (The 1-2-3-4 Path)

Regardless of whether your SD card is blank or has old code, follow these steps in order:

### Step 0: Stop Running Services (Safety First)
If you are updating an existing device, ensure the old service is stopped before unzipping.
```bash
./04_start_service.sh --stop
```
*(If you don't have this script yet, just proceed to Step 1)*

### Step 1: Install or Update
Run this script from any location. It will automatically discover existing installations or establish a new one in your home directory (e.g., `/home/$USER/sensor_sfc/`).
```bash
sudo ./01_install_update.sh
```
*   **What it does:** Automatically fixes permissions, installs drivers, handles path reconciliation, and merges your configuration.
*   **Interactive Test:** At the end, it will ask if you want to run the sensor test immediately. Say **Yes**!

### Step 2: Verify Hardware (Optional)
Prove that the Pi can "see" your sensors. You can run this repeatedly while plugging devices in.
```bash
./02_check_hardware.sh
```

### Step 3: Test Sensors
To perform a 3-minute rapid sensing and cloud-upload test:
```bash
./03_test_sensors.sh
```

### Step 4: Start Production
Go into background recording mode.
```bash
./04_start_service.sh
```

---

## 🛠 Operation Tips

### Adjusting Settings (IDs, Intervals, Retention)
If you want to change the Device ID (e.g., S01, A01) or adjust how often data is recorded/uploaded, use the interactive configuration tool:
```bash
./05_configure.sh
```
*   **Purpose:** Safely updates your `config.yaml` without manual text editing.
*   **Options:** Device ID, Sensing Interval (s), Camera Interval (s), Upload Interval (s), Upload Start Offset (s), Log Upload Interval (s), and Local Retention (days).
*   **When to use:** Run this *after* the initial installation if you need to customize settings for a specific deployment.

### Hot-Plugging Sensors
USB sensors (Camera, Arduino, Tokyo Devices) can be unplugged and moved to a different port while the service is running — auto-discovery picks up the new device path on the next sensing cycle.

The I²C BME280 is the exception: if the I²C bus drops mid-read, the cached SMBus handle isn't refreshed automatically. Restart the service to recover: `./04_start_service.sh --stop && ./04_start_service.sh`.

### Management Commands
*   **Check WiFi:**   `./test_wifi.sh`.
*   **Live Logs:**    `./04_start_service.sh --log`.

---

## ⚠️ Special Hardware: Arduino UNO R4
Due to a Pi 5 hardware limitation, you must flash the Arduino via **PC or Mac**.
1. Open `arduino/gravity_node/gravity_node.ino` in the Arduino IDE on your computer.
2. Select board **"Arduino UNO R4 Minima"** and click **Upload**.
3. Once flashed, connect it to the Raspberry Pi.

---
---

# Sensor SFC v2 インストール & 運用ガイド (日本語)

新しい統合デプロイメントシステムへようこそ。手順を明確な番号順に整理しました。

---

## ⚡ Web クイックスタート (推奨)

新しい機器を立ち上げる最も簡単な方法は **Web セットアップページ**です。1 枚の microSD を作る手順を順に案内してくれます。SD を Pi に挿して電源を入れれば、インストール・service_account.json 配置・ホスト名からの device_id 自動設定・systemd サービス起動まで全て自動です。

👉 **Web セットアップを開く:** https://sodat-control.vercel.app/

ページは 4 ステップウィザード:
1. Raspberry Pi Imager をインストール (PC 側、1 回だけ)
2. Pi Imager で Raspberry Pi OS (64-bit) を microSD に書き込み、Pi Imager のカスタマイズ画面でホスト名 `sNN` (SFC) / `aNN` (API 機構) / Wi-Fi / SSH ユーザを設定 (より小さいイメージが良ければ Lite 64-bit も可)
3. Pi Imager で設定したユーザ名 + センサーを指定し、SD カードに snippet を追記。ページが `/api/firstrun` を fetch し、Vercel 環境変数の `service_account.json` を埋め込んだ cloud-init YAML snippet を File System Access API (📂) で `bootfs/user-data` の末尾に追記 (鍵は研究者の PC に渡らない)。古いブラウザはコピー / ダウンロードのフォールバックあり。Raspberry Pi Imager **v2.0+ が必須** (v2 から cloud-init 方式に変わり、旧 `firstrun.sh` は廃止)
4. SD を取り出して Pi に挿入 → 電源 ON — 以上

`device_id` (`S01`, `S02`, ...) は Pi Imager で設定したホスト名から自動導出されるので、機器ごとに config を編集する必要はありません。

> 🛠️ **プロジェクト初回セットアップ (研究全体で 1 回だけ、機器ごとではありません):**
>
> 1. Google Cloud Console で Service Account を作成し、JSON キーを発行
> 2. その Service Account のメールアドレス (`xxx@xxx.iam.gserviceaccount.com`) を控える
> 3. **共有ドライブ (Shared Drive) を Google Workspace で作成** (drive.google.com 左サイドバー「共有ドライブ」→ 「+ 新規」)。通常の My Drive 配下のフォルダは**使えません** — Service Account は個人ストレージ quota を持たないので、My Drive 配下にアップロードしようとすると必ず `403 storageQuotaExceeded` で失敗します。共有ドライブを使うとそのドライブ自身の quota が消費される仕組み。共有ドライブの中に `DATA/` と `Images/` のような 2 つのフォルダ、そして **`All` と `Images` タブを持つマスタースプレッドシート 1 枚** を用意 (全機器が同じファイルに縦持ちで append する設計)。各フォルダ ID とスプレッドシート ID を控え、`config.yaml.template` の `data_folder_id` / `images_folder_id` / `spreadsheet_id` に貼り付ける
> 4. **その共有ドライブのメンバーに、上記 Service Account のメールアドレスを「コンテンツ管理者 (Content Manager)」権限で追加** (共有ドライブ → メンバーを管理 → SA メール貼り付け → ロール「コンテンツ管理者」)。「編集者」では下位フォルダ作成ができないので不可
> 5. Vercel ダッシュボードで以下の環境変数を追加 (**Project Settings → Environment Variables**、Production + Preview にチェック):
>    - `SODAT_SERVICE_ACCOUNT_JSON_B64` — 値は `base64 < service_account.json | tr -d '\n'` の結果 (1 行の base64 文字列)
>    - `SODAT_ACCESS_TOKEN` — ランダム文字列 (例: `openssl rand -hex 24` の出力)。これが `/api/firstrun` のアクセスゲートのトークン
>    - `SODAT_SPREADSHEET_ID` — マスタースプレッドシートの ID。firstrun snippet が各機器の `config.yaml` に自動注入し、ダッシュボードもこの ID から読む。repo を再デプロイせずに保存先を切替可能
>    - `SODAT_DATA_FOLDER_ID` — ログ/データアップロード先の Drive フォルダ ID。`SODAT_SPREADSHEET_ID` と同様に各機器の `config.yaml` へ初回起動時に自動注入。共有ドライブ内のフォルダを指定すること
>    - `SODAT_IMAGES_FOLDER_ID` — カメラ画像アップロード先の Drive フォルダ ID。`SODAT_DATA_FOLDER_ID` と同じ仕組み
>    - `SODAT_INGEST_URL` / `SODAT_INGEST_TOKEN` — (任意) sodat-matching の Supabase への書き込み窓口（`https://<sodat-matching のドメイン>/api/ingest`）と、その受付用トークン（sodat-matching 側の `SODAT_INGEST_TOKEN` と同じ値）。設定すると firstrun が Pi の `config.yaml` に書き込み、Pi はスプレッドシートと並行して Supabase にも書く
>    - `SODAT_DATA_SOURCE` — (任意) `sheets`（既定）か `supabase`。`supabase` にすると、ダッシュボードはスプレッドシートではなく sodat-matching の Supabase（`field_dashboard()`）から読む
>    - `SODAT_WORKLOG_SPREADSHEET_IDS` — (任意) ダッシュボードの作業履歴カードに表示する TPOCast (AOItrace) 作業履歴スプレッドシートの ID をカンマ区切りで指定。全シートを読んで統合するので、農園・機器ごとに別ファイルで運用できる。未設定時は旧 `SODAT_WORKLOG_SPREADSHEET_ID` (単一)、それも無ければ既定の AOItrace シートを使う。各シートを Service Account に「閲覧者」で共有すること。読めないシートは飛ばし、ダッシュボード全体は止めない
> 6. 再デプロイで env var が反映される
> 7. ラボメンバーには**ガイドページ**の URL を共有:
>    `https://sodat-control.vercel.app/?token=<SODAT_ACCESS_TOKEN の値>`
>    研究者は 4 ステップウィザード (Pi Imager → SD 焼き → snippet → 起動) に着地し、Step 3 が URL のトークンを自動で使います。この URL を知っている = Drive 編集権限の鍵を取得できる、と同義。Slack の DM・1Password・対面など安全な経路で配布
> 8. **ダッシュボード** URL は別途共有: `https://sodat-control.vercel.app/dashboard/sodat-<ランダム>`。ランダムスラッグだけがアクセスゲート (リンクを知っている人は閲覧可)。Pi セットアップウィザードはダッシュボード上部の「Pi セットアップ」リンクから開けるよう統合済み。センサーのグラフ・カメラ画像のほか、**作業履歴カード** (TPOCast の記録を新しい順に表示。Device フィルタ `S01` で `S01-U/M/L` も表示) と参照専用の**タスクリストタブ** (`docs/dashboard/task-list.json`。sodat-matching から書き出した写しで、辞書を更新したら sodat-matching 側で書き出し直して差し替える) を表示する。10 分ごとに自動更新

研究者は `service_account.json` を直接触る必要がありません。トークンローテーション = Vercel の `SODAT_ACCESS_TOKEN` を更新して再デプロイ、で旧 URL が即無効化。SA キー本体のローテーション = Cloud Console で新規発行 → `SODAT_SERVICE_ACCOUNT_JSON_B64` を更新 → 再デプロイ。

> 💡 **なぜ Vercel 標準の Password Protection を使わないのか:** Vercel は Password Protection を Enterprise の "Advanced Deployment Protection" ($150/月) に移行しました。研究プロジェクト規模ではオーバースペックなので、Serverless Function 内でトークン照合 (定数時間比較・env var 駆動) を実装。Free / Pro プランで動作し、即時ローテーション可能。

---

## 🖥️ 手動インストール (フォールバック)

Web セットアップが使えない場合は、Pi Imager のカスタマイズで標準 Pi OS を焼いた後、SSH 経由でインストールできます:

```bash
ssh <ユーザー名>@s01.local
curl -fsSL https://raw.githubusercontent.com/hiroyuki-nobutomo/sodat_control/main/bootstrap.sh | sudo bash
```

インストーラがドライバ・I2C・サービス・Python 環境などをすべて構築し、最後に 2 つだけ質問してきます:

1. **Device ID** — この Pi の機器名 (例: `S01`, `A01`) を選択。
2. **センサーテストを実行しますか?** — **Yes** でハードウェア動作確認まで自動実行。

その後、service_account.json を手動配置:

```bash
# PC 側 (service_account.json が手元にある PC):
scp service_account.json <ユーザー名>@s01.local:~/sensor_sfc/secrets/

# Pi 側でサービスを再起動して反映:
./04_start_service.sh --stop && ./04_start_service.sh
```

---

## 🚀 統合ワークフロー (1-2-3-4 ステップ)

以下のステップに従うだけで完了します。

### ステップ 0: サービスの停止
アップデートの場合は、作業前に必ずサービスを停止してください。
```bash
./04_start_service.sh --stop
```

### ステップ 1: インストール / アップデート (Install/Update)
解凍したフォルダの中で以下のコマンドを実行してください。プロジェクトは自動的にホームディレクトリ (`/home/$USER/sensor_sfc/`) にインストールされます。
```bash
sudo ./01_install_update.sh
```
*   **何をするか:** パーミッション修正、ドライバインストール、パス整理、設定の引継ぎを自動で行います。
*   **テスト:** 最後に「テストを実行しますか？」と聞かれるので、**Yes** と答えてください。

### ステップ 2: ハードウェア確認 (Check Hardware)
Pi がセンサーを認識しているか確認します。デバイスを接続しながら何度でも実行可能です。
```bash
./02_check_hardware.sh
```

### ステップ 3: 動作テスト (Test Sensors)
3分間の高速計測とクラウドへのアップロードを確認します。
```bash
./03_test_sensors.sh
```

### ステップ 4: 本番稼働の開始 (Start Service)
バックグラウンドでの自動記録を開始します。
```bash
./04_start_service.sh
```

---

## 🛠 運用のコツ

### 設定の変更 (ID、記録間隔、データ保持期間)
Device ID (例: S01, A01) の変更や、記録/アップロードの間隔を調整したい場合は、以下の対話型設定ツールを使用してください。
```bash
./05_configure.sh
```
*   **目的:** `config.yaml` を直接編集することなく、安全に設定を更新できます。
*   **設定項目:** Device ID、計測間隔、カメラ間隔、アップロード間隔、アップロード開始オフセット、ログアップロード間隔、ローカルデータ保持期間。
*   **いつ使うか:** インストール完了後、特定の設置場所に合わせて設定をカスタマイズしたい時に実行してください。

### センサーの抜き差し (Hot-Plug)
稼働中に USB センサー（カメラ、Arduino、東京デバイス製品）を抜いたり、別のポートに差し替えたりしても大丈夫です。システムが自動的に新しいポートを検出し、次の計測タイミングで復旧します。

ただし I²C 接続の BME280 は例外で、バスが瞬断するとキャッシュされた SMBus ハンドルが自動で再初期化されません。回復にはサービス再起動が必要です: `./04_start_service.sh --stop && ./04_start_service.sh`。

### 管理用コマンド
*   **WiFi 確認:** `./test_wifi.sh`。
*   **ログ確認:** `./04_start_service.sh --log`。

---

## 🔁 設置済みの Pi で Supabase への書き込みを有効にする (SSH)

sodat-matching への統合（sodat-matching ADR 0020〜0024）の移行期間は、Pi がスプレッドシートと Supabase の両方に書く。設置済みの Pi は SSH で次のとおり更新する（SSH で届かない機器は、書き込み済みの SD カードを送って交換する）。

```bash
ssh <ユーザー名>@s01.local
# 1. プログラムを更新（config.yaml は引き継がれる）
curl -fsSL https://raw.githubusercontent.com/hiroyuki-nobutomo/sodat_control/main/bootstrap.sh | sudo bash
# 2. Supabase の書き込み窓口とトークンを設定（トークンは端末の履歴に残さないよう、先頭に空白を入れて実行）
cd ~/sensor_sfc
 .venv/bin/python3 scripts/util_config.py --ingest-url https://<sodat-matching のドメイン>/api/ingest --ingest-token <受付用トークン>
# 3. 再起動して確認（ログに "Supabase ingest enabled" と "Supabase ingest accepted" が出る）
./04_start_service.sh --stop && ./04_start_service.sh
./04_start_service.sh --log
```

Supabase への書き込みに失敗しても、スプレッドシートへの書き込みは止まらない。取りこぼした分は、sodat-matching の複製処理（sync-sheets）がスプレッドシートから補う。

### 版3で変わったこと（2026-11-30）

1. **Wi-Fi の自己復旧**（`scripts/wlan-keepalive.sh`・root で常駐）
   - 5分ごとに接続と既定ゲートウェイへの到達を確かめる。15分つながらなければ再接続を試す
   - 再接続が2回続けて失敗したら、ネットワークの仕組みと無線の装置を再起動する
   - 30分つながらなければ Pi を再起動する。起動から30分以内と、24時間で3回を超える再起動はしない
   - 省電力は毎回切る。記録は `/var/log/sodat-wlan-keepalive.log`
2. **センサー故障の扱い**：アプリ全体の強制再起動をやめた。失敗したセンサーだけ、3回続けて失敗したら5分ごと、
   6回続けて失敗したら30分ごとに読みに行き、そのたびに装置の接続をつなぎ直す。他のセンサーとカメラは止まらない
3. **稼働の通知**：10分ごと（`heartbeat_interval_seconds`）に、版・Wi-Fi の強さ・故障中のセンサー・未送信の件数・
   空き容量を受付API へ送る。SSID は送らない。受付の設定（`ingest_url`・`ingest_token`）が無いときは送らない
4. **版の記録**：起動時にログへ `Program version: 3+<コミット>` を書き、稼働の通知にも付ける

更新後は次を確かめる。

```bash
systemctl is-active sodat-wlan-keepalive        # active
iw wlan0 get power_save                         # Power save: off
cat ~/sensor_sfc/VERSION ~/sensor_sfc/BUILD     # 3 と コミット
grep -E "Program version|Heartbeat" ~/sensor_sfc/log/app.log | tail -3
```

---

## ⚠️ ハードウェアに関する注意: Arduino UNO R4
Pi 5 の制限により、Arduino へのプログラム書き込みは **PC または Mac** で行う必要があります。
1. PCの Arduino IDE で、本パッケージの `arduino/gravity_node/gravity_node.ino` を開きます。
2. ボードに **"Arduino UNO R4 Minima"** を選択して **Upload** します。
3. 書き込み後、Arduino を Pi に接続してください。