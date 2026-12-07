# WatchRTM 実機セットアップと接続仕様

論文「Apple Watchのデータを利用した多目的 RTM の開発」の第3節と図2に基づき、Apple Watchの計測値をOpenRTM-aistへ取り込み、他のRTCやPCの連携アプリに提供します。コマンドはリポジトリのルートから実行します。

## Windowsですぐに試す

1. GitHubからリポジトリを取得し、ルートフォルダーを開きます。
2. `Start-Demo-Windows.cmd` をダブルクリックします。初回はPythonライブラリをPyPIから `.deps` にインストールします。OpenRTM-aist 2.1.0のPython版と、インストール時に選択した `python` が必要です。
3. ブラウザーの `http://127.0.0.1:8080/` に心拍、方位、加速度、睡眠、機器コマンドが表示されます。カーテン全開・全閉、照明、心拍低下アラームが合成データで発生します。デモは模擬出力モードで、記録先は `data/demo.sqlite3` です。

デモを起動するたびに合成データを送ります。履歴は `data/demo.sqlite3` に残ります。ポート `8765` と `8080` を使用します。ターミナルで起動する場合は `python -m pip install -r requirements.txt`、`python -m watchrtm --config config.demo.json` を実行し、別のターミナルで `python scripts/demo.py --open-browser` を実行します。

<a id="rtceditor-setup"></a>

## RTSystemEditorでのRTC起動

- [4つを一括起動する](#rtcを一括起動する)
- [1つずつ個別に起動する](#rtcを個別に起動する)

OpenRTMのネームサーバーをローカルで起動し、OpenRTPのRTSystemEditorに `127.0.0.1:2809` を追加します。以下のコマンドは、リポジトリのルートで実行します。起動後、RTSystemEditorのネームサーバー表示を更新すると、起動したRTCを確認できます。

コマンド例は Python 3.13＋OpenRTM-aist 2.1.0 を基準にしています。事前に `py -3.13 -c "import OpenRTM_aist, RTC"` が成功することを確認し、同じPythonで `py -3.13 -m pip install -r requirements.txt` を実行します。専用の仮想環境を用意済みなら、各コマンドの `py -3.13` を `.\.venv\Scripts\python.exe` に置き換えられます。Python 3.12.3＋OpenRTM-aist 2.0.2 で試す場合は `py -3.12` を使います。

### RTCを一括起動する

**自動で接続・活性化する場合**は、次のコマンドで4つのRTCをまとめて起動します。

```powershell
py -3.13 -m watchrtm --config config.demo.json --rtm-config rtc.nameserver.conf
```

**RTSystemEditorで接続・活性化する場合**は、末尾に `--manual` を付けます。4つのRTCはまとめて起動します。

```powershell
py -3.13 -m watchrtm --config config.demo.json --rtm-config rtc.nameserver.conf --manual
```

手動の場合は、[接続と活性化の手順](#rtcを個別に起動してデモを試す)のポート接続と活性化を行います。模擬データを送るには、活性化後に別の端末で `py -3.13 scripts/demo.py --open-browser` を実行します。

### RTCを個別に起動する

一括起動中のホストがあれば停止します。起動したいRTCのコマンドを選び、複数起動するときはRTCごとに別の端末で実行します。

**入力RTC（WatchDataInputRTC）**

```powershell
py -3.13 -m watchrtm.input --config config.demo.json --rtm-config rtc.nameserver.conf
```

**解析RTC（WatchDataAnalyzerRTC）**

```powershell
py -3.13 -m watchrtm.analyzer --config config.demo.json --rtm-config rtc.nameserver.conf
```

**SwitchBot出力RTC（Send）**

```powershell
py -3.13 -m watchrtm.output switchbot --config config.demo.json --rtm-config rtc.nameserver.conf
```

**アラーム出力RTC（ExternalAlarmRTC）**

```powershell
py -3.13 -m watchrtm.output alarm --config config.demo.json --rtm-config rtc.nameserver.conf
```

[接続・活性化と模擬データの送信](#rtcを個別に起動してデモを試す)

## システム構成と論文との対応

```text
Apple Watch   CoreMotion（加速度・方位）＋ HealthKit（心拍・睡眠）
   │ WatchConnectivity
iPhone        SwiftUI転送アプリ
   │ Wi-Fi / WebSocket
PC    WebSocket受信 → WatchDataInputRTC
                         │ 横・上下の加速度、方位、心拍数
                         ▼
                     WatchDataAnalyzerRTC
                         ├─ 横振り・上下振りの方向 → Send
                         │                         └→ SwitchBotのカーテン・照明
                         └─ 心拍低下の検出 → ExternalAlarmRTC
                                             └→ マイコンのブザー（BuzzerAlarm・Arduino Nano）／Apple Watch通知
```

論文の入出力構成に対応する4つのRTCを使います。解析RTCが出した検出結果を、`Send` がカーテンの開閉・照明設定に、`ExternalAlarmRTC` が鳴動・通知に割り当てます。図は既定のRTC間の接続を示します。外部RTC向けの加速度・睡眠の出力を含め、各RTCの型と値は [RTCのデータポート](#rtcのデータポート) を参照してください。

WebSocket受信サーバーは計測値を、各出力RTCは機器操作の結果をSQLiteに保存します。ダッシュボードでは保存された睡眠記録の重複区間を結合し、直近24時間の睡眠が目標に届いた日は登録済みの集中作業を、届かなかった日は軽作業を先に表示します。画面のデータはローカルの `GET /api/v1/status` からも取得できます。

## 実機のセットアップ

### 1. PCホスト

Windowsで `Start-Host-Windows.cmd` を開くと、PCホストが起動し、既定のブラウザーでダッシュボードが開きます。このウィンドウを開いたまま使ってください。`config.json` があれば優先し、初回は模擬出力の `config.example.json` を使います。iPhoneに入力するトークンは起動ウィンドウの `iPhone connection token:` に表示されます。SwitchBotの認証情報を渡す場合は、下記のPowerShellから起動してください。

デモを停止し、WatchRTMフォルダーでPowerShellを開きます。`config.example.json` をコピーし、まず `dry_run` を `true` のまま通信を確認します。

```powershell
python -c "import OpenRTM_aist, RTC; print(OpenRTM_aist.__file__)"
python -m pip install -r requirements.txt
Copy-Item config.example.json config.json
$env:WATCHRTM_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(24))"
$env:WATCHRTM_TOKEN
python -m watchrtm --config config.json
```

PCとiPhoneを同じWi-Fiに接続します。PCのLAN側IPv4アドレスは `ipconfig` で確認できます。Windowsが受信許可を表示した場合は、利用するプライベートネットワークでPCのTCP `8765` を許可します。`ws://` ではデータとトークンが平文で流れるため、実データの送信には管理されたLANを使うか、信頼できる証明書を `tls_cert` と `tls_key` に設定して `wss://` を利用します。ブラウザーダッシュボードはPCのループバックに限定しています。

### 2. Apple WatchとiPhone

1. MacのXcodeで `apple/WatchRTM.xcodeproj` を開きます。対象はiOS 17以降とwatchOS 10以降です。
2. `apple/Identifiers.xcconfig` の `PHONE_BUNDLE_ID` を開発チーム固有の値に変更します。両ターゲットの **Signing & Capabilities** で同じApple Developer Teamを選び、Watch側のHealthKitを確認します。Watch側のBundle IDとiPhoneへの関連付けは `PHONE_BUNDLE_ID` から設定されます。
3. `WatchRTM iPhone` スキームでペアリング済みの実機iPhoneにビルド・実行し、Watch側にもアプリをインストールします。iPhoneアプリで `ws://<PCのIP>:8765/watch` と `WATCHRTM_TOKEN` を入力し、「転送を開始」します。iPhoneのローカルネットワークアクセスを許可します。
4. Watchで「計測を開始」を押し、HealthKitの心拍読み取りとワークアウト利用を許可します。ワークアウトセッション中にCoreMotionと心拍の取得を継続します。Watchで「睡眠ログを送信」を押すと、読み取りを許可した直近48時間のApple WatchのHealthKit睡眠レコードを送信します。睡眠記録には事前にApple Watchの睡眠計測設定が必要です。
5. PCダッシュボードで加速度と心拍の受信を確認し、時計画面を閉じた状態でも継続するか確認します。展示中はiPhoneアプリを前面に置くと再接続が安定しやすくなります。iOSのバックグラウンド実行には時間制限があり、心拍と睡眠はiPhoneの送信キューから再送し、古い加速度は破棄します。

### 3. SwitchBotとArduino Nano

- **SwitchBot Curtain / Curtain 3**。Hubのクラウド連携を有効にし、`output.curtain_id` に登録済みのデバイスIDを設定します。PowerShellの `SWITCHBOT_TOKEN` と `SWITCHBOT_SECRET` にSwitchBot APIの値を入れてホストを起動します。腕を指定方位に向け、正方向の横振りで全開、負方向で全閉です。論文で具体例として説明される上下動による照明調光は、対応するColor Bulb等の `output.light_id` と `rules.light_enabled: true` を設定します。正方向で増光、負方向で減光です。明るさは `bright_percent` と `dim_percent` で設定します。
- **Arduino Nano（クラシック / ATmega328P）**。Arduino IDEで `arduino/ExternalAlarm/ExternalAlarm.ino` を書き込みます。外付けのBluetooth Classic SPPモジュール（例 HC-05）をデータモード、UART 9600 baudで使用します。モジュールTX→Nano D2、Nano D3→モジュールRX、GND共通です。モジュールRXが3.3 V系ならD3の5 V信号を適切にレベル変換し、モジュール電源は使用する基板仕様に合わせます。D9には適切な定格のパッシブ圧電ブザーを接続します。電流の大きいブザーはトランジスター等のドライバーを介します。PCでペアリングし、**送信側SPP COMポート**を `output.serial_port`（例 `COM7`）に指定します。USB書き込み用のCOMポートとは別です。
- 実機出力は `output.dry_run` を `false` にしてホストを再起動すると有効になります。SwitchBotのAPI受理とカーテン動作の完了は別なので、最後まで動くことを目視確認します。アラームは、運転を伴わない展示・机上検証用の心拍低下通知です。心拍だけで眠気や覚醒状態を判定する用途に使えません。

### マイコンのブザーで鳴らす（BuzzerAlarm）

`arduino/BuzzerAlarm/BuzzerAlarm.ino` は、`tone()` が使えるArduinoボードならどれにでも書き込めるブザー用スケッチです。心拍低下を検出すると、`ExternalAlarmRTC` の鳴動命令を受けてブザーを3秒鳴らします。論文の構成（Bluetooth経由で外部アラームを鳴らす）に合わせ、通常はPCと **Bluetooth LE**（`alarm_target: board_ble`）でつなぎます。Bluetooth LEのないボードは、USBのシリアル（`alarm_target: serial`）で鳴らせます。どのボードかはスケッチがコンパイル時に判断するので、書き換えるのはスケッチ冒頭の設定だけです。

| 設定 | 既定値 | 内容 |
| --- | --- | --- |
| `buzzerPin` | `14` | ブザーをつないだピン。メイン基板のBZ1はIO14 |
| `serialBaud` | `9600` | シリアルの通信速度。`output.serial_baud` と同じ値にする。ESP32-S3などのネイティブUSBでは無視される |
| `beepFrequency`・`beepOn`・`beepOff`・`ringDuration` | 4800 Hz・150 ms・150 ms・3000 ms | 鳴らし方。ブザーの共振周波数に近いほど大きく鳴る |

| ボード | Bluetooth LE | シリアル | 実機確認 |
| --- | --- | --- | --- |
| メイン基板（SKHK.DGKproto3、ESP32-S3） | ESP32のBLEライブラリ | USB（J28） | 確認済み（2026-12-07） |
| Bluetooth LE付きのほかのESP32（ESP32、ESP32-C3など） | ESP32のBLEライブラリ | USB | 未確認 |
| Arduino Nano 33 BLE、Nano 33 IoT、MKR WiFi 1010、UNO WiFi Rev2、UNO R4 WiFi、Nano RP2040 Connect | ArduinoBLEライブラリ（ライブラリマネージャーで入れる。入れないとシリアルのみでコンパイル） | USB | 未確認 |
| Bluetooth LEのないボード（Arduino Uno・Nano、ESP32-S2など） | なし | USB | 未確認 |

ブザーはパッシブ（圧電）ブザーを使います。ピンから直接流せない電流のブザーはトランジスター等のドライバーを介します。BuzzerAlarm以外のファームウェアでも、[OpenRTP / RTSystemEditorと接続仕様](#openrtp--rtsystemeditorと接続仕様) の表にあるBluetooth LEかシリアルの取り決めを実装すれば同じように鳴らせます。

1. Arduino IDEで使うボードを選び、スケッチ冒頭の `buzzerPin` をブザーのピンに合わせて書き込みます。メイン基板の手順は下の「メイン基板で使う」を参照してください。
2. PCのBluetoothをオンにし、WatchRTMフォルダーで `Check-BoardAlarm-Windows.cmd` を開きます。初回は `bleak` を `.deps` にインストールし、8秒間探して `Alarm board AA:BB:CC:DD:EE:FF | name=WatchRTM Alarm` のように表示します。WindowsのBluetooth設定でのペアリングは不要です。表示されたアドレスを `config.board-alarm.json` の `output.alarm_ble_address` に入れ、もう一度 `Check-BoardAlarm-Windows.cmd` を開いて `Bluetooth OK` を確認します（この確認では鳴らしません）。
3. 既存のPCホストまたはデモを停止し、`Start-Host-Windows.cmd config.board-alarm.json` を実行します。この設定は別のデータベースを使い、アラームを実機に出力します（SwitchBotは機器IDが空なので「設定なし」になります）。
4. PCダッシュボードで **「心拍低下テストを送る」** を押し、ブザーが鳴ること、履歴が **「鳴動（テスト）／受理」** になることを確認します。「受理」はボードがBluetoothで鳴動命令を受け取ったことを示します。Bluetoothの接続を毎回やり直すため、押してから鳴るまで数秒かかることがあります。

アラームのBLEサービスは暗号化やペアリングを使わないため、近くのBLE機器からも鳴らせます。展示・机上検証での利用を前提にしています。

**有線（USB）で使う場合**: スケッチはどのボードでも、`Serial` の `ALARM <uuid>` / `OK <uuid>` 行プロトコルに応答します。ボードをPCにつないだまま、デバイスマネージャーの「ポート（COMとLPT）」か `python -m serial.tools.list_ports -v` でポートを探し、`output.serial_port` にそのポート名（例 `COM5`）を入れ、`output.alarm_target` を `serial` にします（RTSystemEditorで切り替える方法は [アラーム出力RTC](#アラーム出力rtcexternalalarmrtc) を参照）。PCは `OK` が届くまで0.5秒ごとに同じ行を送り直し（最大2秒）、ボードは同じIDでは1回だけ鳴らします。ESP32-S3のUSBポートはRTSとDTRの組み合わせでリセットやダウンロードモードに入ることがあるため、PCはDTR・RTSを下げたままポートを開きます。このため、USBをマイコン自身が扱うESP32以外のボード（Leonardo、Nano 33 BLEなど）では `OK` が返らないことがあります。その場合はBluetooth LEを使います。Arduino IDEのシリアルモニターはポートを占有するので閉じておきます。

#### メイン基板で使う

ロボットのメイン基板（SKHK.DGKproto3、ESP32-S3-WROOM-1）では、基板に載っているブザーBZ1（IO14）が鳴ります。スケッチの既定値はこの基板に合わせてあります。ESP32-S3はBluetooth Classicを持たないため、Arduino Nanoで使うSPPは使えません。

1. Arduino IDEにEspressifの `esp32` ボードパッケージを入れ、ボード `ESP32S3 Dev Module`、**USB Mode: Hardware CDC and JTAG**、**USB CDC On Boot: Enabled** を選びます（USB CDC On Bootが無効だと `Serial` がJ28につながらず、USBでは鳴らせません。Bluetooth LEでは鳴らせます）。J28（USB-C）をPCにつなぎ、`arduino/BuzzerAlarm/BuzzerAlarm.ino` を書き込みます。容量不足で書き込めない場合は **Partition Scheme** を `Huge APP (3MB No OTA/1MB SPIFFS)` にします。書き込めない場合はSW4（BOOT）を押したままSW2（RESET）を押してから再度書き込みます。**基板に入っている走行用ファーム（`simple_trace`）は上書きされます。** ロボットに戻すときは走行用ファームを書き込み直します。
2. 書き込み後はUSBケーブルをPCから外し、USB充電器かモバイルバッテリーでJ28に給電します。ESP32-S3はUSBの電源（U5）で動くため、電源基板（J8・J9）はつながなくても鳴ります。**このスケッチはモータードライバU1・U6の入力（IO15・16・40・41・47・48）を操作しません。** 電源基板と電池はつながずに使ってください。

音について: BZ1の周波数特性（3.00 Vp-p矩形波、10 cm）では、最も音圧が高いのは約6.9 kHzの鋭いピーク（約87 dB）で、次が約4.8 kHz（約82 dB）です。6.9 kHz付近を往復させる音は甲高く威圧的だったため、スケッチは約4.8 kHzの単音を0.15秒鳴らして0.15秒止める断続音（ピッ・ピッ・ピッ）を3秒間出します。`tone()` はデータシートの測定条件と同じデューティ50%の矩形波を出します。値はグラフからの読み取りで、実際の音圧は基板と筐体で変わります。

### カーテン3をHubなしで動かす（Windows Bluetooth）

**レールへの取り付けなしで動作確認する場合**は、`output.dry_run` を `true` に設定します。`Check-Curtain3-Windows.cmd` を開き、`Bluetooth OK` と表示されれば、設定したカーテン3本体がBluetoothの状態照会に応答しています。この照会は校正前でも実行でき、モーターを動かしません。Apple Watchを使う場合はPCホストの操作者がジェスチャーを行い、PCダッシュボードの「機器へのコマンド」に「全開」「全閉」が「模擬出力」で記録されることを確認します。合成データで試す場合は、PCホストを止めて `Start-Demo-Windows.cmd` を開きます。

SwitchBot純正アプリで本体をレールに取り付けた状態で移動距離を調節し、純正アプリで全開・全閉を確認します。PCをBluetoothの届く場所に置き、WatchRTMフォルダーのPowerShellで実行します。

```powershell
python -m pip install --target .\.deps -r .\requirements-ble.txt
$env:PYTHONPATH = "$((Resolve-Path .\.deps).Path);$env:PYTHONPATH"
python -m watchrtm.curtain_ble
```

Windows x64のPython 3.13を使用します。`config.json` に個体情報を設定した後は `Check-Curtain3-Windows.cmd` でも状態照会を実行できます。

スキャンは読取り専用です。操作する個体のBLE MACを純正アプリのデバイス情報と照合し、`calibrated=True` を確認してください。`config.json` の `output.curtain_ble_address` に **完全なBLE MACアドレス** を入れます。この項目を指定すると、そのカーテンはBluetooth経由で全開・全閉します。カーテンのクラウド認証情報は不要です。まず `dry_run: true` でジェスチャーを確認します。続いて `dry_run: false` に切り替えてホストを再起動し、開・閉を一回ずつ試します。新しい接続トークンが表示された場合はiPhoneに入力します。ダッシュボードの「受理」は機器から応答が返ったことを示します。全開・全閉の到達は実機で確認します。

未校正、動作中、または別の機器と通信中のカーテンには、開閉命令の送信を見合わせます。送信中に応答が途切れた場合は、機器の位置を確認してからもう一度試します。 [カーテン3の公式BLE仕様](https://github.com/OpenWonderLabs/SwitchBotAPI-BLE/blob/latest/devicetypes/curtain3.md)

### 4. ジェスチャーと心拍を調整する

静止時の腕の方位をダッシュボードで読み、`heading_deg` と `heading_tolerance_deg` を調整します。磁北基準が利用できないWatchではセッション開始時が方位の基準です。装着側とWatch本体の向きによって横方向の符号が変わるため、模擬出力モードで開閉を確認します。加速度は重力成分を除いた `g` 単位で、カーテンはWatchのX軸を水平面に投影した成分、照明は上下成分を使います。一度静止域に戻してから次のコマンドを受け付けます。

心拍低下通知は直近の閾値超えサンプルの中央値（最低3件）からの低下量と絶対閾値を併用します。既定は `55 bpm` 以下かつ `12 bpm` 以上の低下が新しい計測値で2回連続した場合です。加速度・心拍の判定閾値、クールダウン、睡眠目標、照明機種、SPPモジュール、配線ピン、アラーム鳴動時間は論文に記載がなく、この実装で選んだ初期設定です。

## Apple Watch本体の心拍低下アラームを机上で実証する

論文の構成ではArduino Nanoから外部アラームを鳴らします。`output.watch_alarm: true` を選ぶと、同じOpenRTMの心拍低下判定をiPhone経由でApple Watchに送り、Watchアプリが通知音付きの通知を登録します。`watch_alarm` の既定値は `false` です。この実証は心拍低下の通知を確認するためのもので、心拍値から眠気の有無を診断するものではありません。実証は運転を伴わない場所で行います。

1. MacのXcodeで `apple/WatchRTM.xcodeproj` を開き、iPhone・Apple Watchアプリを両方の実機へビルドします。iPhoneのWatch RTMとApple WatchのWatch RTMを開きます。
2. 既存のPCホストまたはデモを停止し、WindowsのWatchRTMフォルダーで `Start-Host-Windows.cmd config.watch-alarm-demo.json` を実行します。この設定は、通常とは別のデータベースを使い、Watch通知だけを実機出力します。iPhoneに起動時の接続トークンを入力します。
3. Watchの消音モードを解除します。Watch RTMの「警告音を試す」は収録音を直接再生し、「警告通知を試す」は心拍低下時と同じ通知経路で音を鳴らします。通知の初回確認では許可を選びます。どちらもPCやiPhoneからの転送は不要です。通知音を確認したら「計測を開始」を押し、両方のアプリを前面にしてPCダッシュボードにデータが届いたことを確認します。
4. PCダッシュボードで **「心拍低下テストを送る」** を押します。初期設定では内部のテストデータを `80 → 80 → 80 → 52 → 52 bpm` と変化させます。Watchの通知音を実際に聞き、履歴が **「鳴動（テスト）／Watch通知登録済み」** になることを確認します。音量や触覚はApple Watchの通知設定に従います。この履歴はアプリが通知を登録した証拠です。テスト値は心拍ログには入らず、実測の判定基準も変更しません。

既定の実測判定は、55 bpm以下かつ基準から12 bpm以上低い測定値が2回続いたときです。閾値を確認するために実際の心拍を下げる操作は不要です。

## OpenRTP / RTSystemEditorと接続仕様

[RTCの一括起動・個別起動](#rtceditor-setup)で、RTSystemEditorを使う場合の起動方法を選べます。

| インターフェース | ペイロード |
| --- | --- |
| iPhone → `WS /watch` | テキストJSON `{"v":1,"id":"<batch UUID>","samples":[...]}`。LANでは `Authorization: Bearer <token>`。1～96件。SQLiteコミット後 `{"v":1,"ack":"<batch UUID>","stored":件数}` を返信 |
| 共通サンプル | `id` UUID、`kind`、`t` Unix時刻（秒）。`motion` は `ax`、`ay`、`az`、`lateral`、`vertical`（g）、`yaw`（°）、`frame`（`magnetic` / `relative`）。`heart` は `bpm`。`sleep` は `start`（秒）、`stage`（HealthKit値）、`t`（終了時刻） |
| PC → アラーム基板（BLE） | サービス `f2239bea-6ff4-4056-9f1e-09713e2e782b` の特性 `f2239beb-6ff4-4056-9f1e-09713e2e782b` にアラームIDの16バイトを書き込み要求（応答あり）で送信 |
| PC → アラーム基板（シリアル。BuzzerAlarm: USB、Nano: SPP） | `ALARM <uuid>\n` を送信し `OK <uuid>\r\n` を待機。応答がなければ0.5秒ごとに再送（最大2秒） |

#### RTCのデータポート

##### 入力RTC（WatchDataInputRTC）

WebSocket受信サーバーと共有する `Store` から新着サンプルを取得し、種類ごとの出力ポートに書き込みます。RTCの入力ポートはありません。`tm` は計測時刻（睡眠は終了時刻）です。1つの `motion` サンプルは4つのポートに同じ `tm` で出力されます。

| 出力ポート | 型 | 内容 |
| --- | --- | --- |
| `acceleration` | `RTC::TimedAcceleration3D` | 重力を除いた加速度 `ax`、`ay`、`az`（m/s²、Watch本体の座標系） |
| `lateralAcceleration` | `RTC::TimedDouble` | 水平方向の加速度（m/s²）。Watchのx軸を水平面に投影した成分 |
| `verticalAcceleration` | `RTC::TimedDouble` | 上下方向の加速度（m/s²、上向きが正） |
| `heading` | `RTC::TimedDouble` | 方位（°、0以上360未満）。基準はサンプルの `frame`（磁北または計測開始時） |
| `heartRate` | `RTC::TimedDouble` | 心拍数（bpm） |
| `sleep` | `RTC::TimedDoubleSeq` | `[開始時刻, 終了時刻, ステージ]`。時刻はUnix秒、ステージはHealthKitの値 |

標準構成では `acceleration` と `sleep` は未接続です。ダッシュボードの睡眠時間は、SQLiteに保存された睡眠記録から集計します。

入力RTC、WebSocket受信サーバー、ダッシュボードが同じプロセスで動作します。`--config` で待受アドレス・ポート、SQLiteファイル、TLSを設定します。省略時は `ws://127.0.0.1:8765/watch` で待ち受け、`data/watch.sqlite3` に保存します。ダッシュボードは既定で `http://127.0.0.1:8080/` で利用でき、`dashboard_port: 0` で無効にできます。LANから受信する場合は、PCホストのセットアップと同じように `WATCHRTM_TOKEN` を設定します。

##### 解析RTC（WatchDataAnalyzerRTC）

横・上下の加速度と方位を `tm` で突き合わせ、1つのモーションサンプルに組み直します。ジェスチャー判定にはこの3ポートをすべて接続してください。加速度はm/s²からgに戻して閾値と比較します。心拍は直近の基準と比較し、低下を検出します。

| 入力ポート | 型 | 判定への使い方 |
| --- | --- | --- |
| `lateralAcceleration` | `RTC::TimedDouble` | 横振りの大きさと向き |
| `verticalAcceleration` | `RTC::TimedDouble` | 上下振りの大きさと向き |
| `heading` | `RTC::TimedDouble` | 横振り判定の方位条件と、モーションサンプルの組み立て |
| `heartRate` | `RTC::TimedDouble` | 心拍低下の判定（bpm） |

| 出力ポート | 型 | 検出結果 |
| --- | --- | --- |
| `lateralGesture` | `RTC::TimedShort` | 横振りの方向。正方向は `1`、負方向は `-1` |
| `verticalGesture` | `RTC::TimedShort` | 上下振りの方向。上方向は `1`、下方向は `-1` |
| `heartRateDropDetected` | `RTC::TimedBoolean` | 心拍低下の条件成立時に `true` を1回出力 |

検出結果の `tm` は解析RTCが出力した時刻です。

`--config` で指定したJSONの `rules` を使います。省略時は既定の解析ルールを使います。`config.demo.json` では上下振りの判定が有効です。

##### SwitchBot出力RTC（Send）

ジェスチャーの検出結果を機器操作に割り当て、SwitchBotへ送信します。RTCの出力ポートはありません。

| 入力ポート | 型 | 機器への割り当て |
| --- | --- | --- |
| `curtainCommand` | `RTC::TimedShort` | `1` でカーテン全開、`-1` で全閉 |
| `lightCommand` | `RTC::TimedShort` | `1` で `output.bright_percent`、`-1` で `output.dim_percent` に照明を設定 |

このコマンドは `Send0` を模擬出力モードで起動します。

##### アラーム出力RTC（ExternalAlarmRTC）

心拍低下の検出結果を受け取り、コンフィギュレーション `alarm_target` で選んだ先に鳴動を指示します。Bluetooth LEでBuzzerAlarmを書き込んだマイコン（メイン基板など）を、USBまたはBluetooth SPPでアラーム基板（BuzzerAlarm・Arduino Nano）を鳴らすか、iPhoneが取得する通知待ちの記録を作ってApple Watchに通知します。RTCの出力ポートはありません。

| 入力ポート | 型 | 機器への割り当て |
| --- | --- | --- |
| `alarmCommand` | `RTC::TimedBoolean` | `true` で鳴動または通知を要求 |

| コンフィギュレーション | 値 | 内容 |
| --- | --- | --- |
| `alarm_target` | `board_ble` / `serial` / `watch` | 鳴らす先。`board_ble` はBuzzerAlarmを書き込んだマイコン（Bluetooth LE）、`serial` はCOMポート経由のアラーム基板（BuzzerAlarmのUSB、またはArduino NanoのSPP）、`watch` はApple Watchの通知 |
| `alarm_ble_address` | `AA:BB:CC:DD:EE:FF` 形式 | `board_ble` で使うアラーム基板のBLEアドレス |
| `serial_port` | `COM5` など | `serial` で使うCOMポート |

起動時の値は `--config` で指定したJSONの `output` から作ります。`output.alarm_target` を書けばその値、書かなければ `watch_alarm: true` なら `watch`、`serial_port` だけを設定していれば `serial`、それ以外は `board_ble` です。

**RTSystemEditorで切り替える**: `ExternalAlarmRTC0` を選び、Configuration Viewの `default` セットで `alarm_target` のラジオボタンやアドレス・ポートを変更して **Apply** を押します。活性化中は次の実行周期（20 ms）から、非活性なら活性化したときから新しい値で鳴らします。切り替えはホストの端末に `ExternalAlarmRTC alarm_target=...` と表示され、次の鳴動から有効です。この値はJSONには書き戻されないため、ホストを再起動するとJSONの値に戻ります。`output.dry_run: true` の模擬出力モードでは、どの先を選んでも「模擬出力」として記録します。一括起動のホストでは、`watch` に切り替えるとiPhoneへの通知中継もその場で有効になります。入力RTCを別のプロセスで起動している場合は、入力側のJSONにも `output.watch_alarm: true` を設定してください。

このコマンドは `ExternalAlarmRTC0` を模擬出力モードで起動します。

両出力RTCは、入力の `tm` から8秒を過ぎた操作を実行せず、結果を `expired` として記録します。`tm` が0の場合は入力の処理時刻を使います。

### RTCを個別に起動してデモを試す

1. 個別起動で試す場合は、[個別起動コマンド](#rtcを個別に起動する)で入力RTCと解析RTCを起動します。RTSystemEditorで `WatchDataInputRTC0` の `lateralAcceleration`・`verticalAcceleration`・`heading`・`heartRate` 出力を、`WatchDataAnalyzerRTC0` の同名の入力に `corba_cdr`・`push`・`flush` で接続します。
2. 模擬出力まで確認する場合は、SwitchBot出力RTCとアラーム出力RTCを起動して（手動一括起動の場合は起動済み）、[出力RTCの接続表](standalone-output.md#解析rtcと接続する) に従って接続します。デモでは入力・解析・出力の各RTCに同じ `config.demo.json` を指定します。これで出力RTCの模擬実行結果も入力RTC側のダッシュボードに表示されます。出力RTC、解析RTC、入力RTCの順に活性化します。
3. iPhoneから計測値を送るか、模擬出力の構成で以下を別の端末から実行します。トークンを指定した場合は、送信側の端末にも同じ `WATCHRTM_TOKEN` を設定します。

```powershell
py -3.13 scripts/demo.py --open-browser
```

手動テストでデータの流れを追う場合は、入力RTCと解析RTCそれぞれの起動コマンドに `--verbose` を追加します。入力側ではWebSocketの受信・保存・重複件数と出力ポートへの書き込み件数が、解析側では受信したサンプル数と検出結果が表示されます。

終了するときは、送信を止めてから起動した各端末で Ctrl+C を押します。

## 検証


`python -m unittest discover -s tests -v` は、インストール済みのOpenRTM-aistを使用します。WebSocket認証、データ検証と重複排除、50 Hzの実行コンテキスト、カーテン・照明命令、心拍低下通知の中継用API、睡眠集計を確認します。BLEのテストでは、未校正・動作中のカーテンへの送信を防ぐ条件と、アラーム基板へのアラームIDの書き込みも確認します。ArduinoファームウェアはArduino AVR core 1.8.6でATmega328P向けのコンパイル・リンクを確認済みです。`BuzzerAlarm.ino` は、メイン基板（ESP32S3 Dev Module）で警告なくコンパイル・書き込みし、Bluetooth LE接続（`board_ble`）とUSB接続（`serial`、9600 baud設定）のどちらでもPCホストのダッシュボードから鳴動と受理を実機で確認済みです（2026-12-07、電源基板と電池を外したUSB給電）。ほかのボード（ArduinoBLEを使うボード、Bluetooth LEのないボード、ほかのESP32）では、まだコンパイルも実機確認もしていません。物理的な開閉や通知の鳴動は、利用する環境で実機確認が必要です。

## 公式資料

- [OpenRTM-aist 2.1.0のダウンロード](https://openrtm.org/en/download/)
- [Apple Watchのワークアウトアプリ](https://developer.apple.com/documentation/healthkit/build-a-workout-app-for-apple-watch)
- [Watch Connectivityでの転送](https://developer.apple.com/documentation/watchconnectivity/transferring-data-with-watch-connectivity)
- [SwitchBot API v1.1](https://github.com/OpenWonderLabs/SwitchBotAPI)
- [Arduino Nano](https://docs.arduino.cc/hardware/nano/)
