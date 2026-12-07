# Apple Watchのデータを利用した多目的RTC

RTミドルウェアコンテスト2026応募作品「WatchRTM」です。Apple Watchで取得した腕の加速度・方位、心拍数、睡眠記録をiPhone経由でPCに送ります。入力RTCは計測値を種類ごとに出力し、解析RTCは横振り・上下振りの方向と心拍低下を検出します。出力RTCはその検出結果をカーテンの開閉、照明の調光、マイコン（ESP32-S3メイン基板など）またはArduino Nanoのブザー、Apple Watchの通知に割り当てます。

PCのダッシュボードでは、計測値、睡眠時間に応じた作業の優先度、機器操作の履歴を確認できます。計測値と操作結果はPC上のSQLiteに保存します。 [システム構成図](docs/setup.md#システム構成と論文との対応)

WatchアプリはCore MotionとHealthKitで計測し、WatchConnectivityでiPhoneへ転送します。iPhoneはWebSocketでPCへ中継します。PC上のRTCを差し替えたり追加したりできるよう、計測値と検出結果は情報ごとに分けたOpenRTMの標準データ型（`TimedDouble`、`TimedBoolean` など）のポートで受け渡します。

## 起動方法を選ぶ

| やりたいこと | 起動手順 |
| --- | --- |
| 実機なしで、まずPC上の動作を試す | [Windowsでデモを動かす](#windowsでデモを動かす) |
| 4つのRTCを一括起動して、RTSystemEditorで確認する | [一括起動（自動接続・手動接続）](docs/setup.md#rtcを一括起動する) |
| 必要なRTCを1つずつ起動して、RTSystemEditorでつなぐ | [個別起動（RTCごとのコマンド）](docs/setup.md#rtcを個別に起動する) |

## 開発環境と使用機器

| 部分 | 環境・言語 | 使用機器・ライブラリ |
| --- | --- | --- |
| RTミドルウェア | Windows、Python 3.13、OpenRTM-aist 2.1.0-RELEASE Python版 | PC、omniORB、SQLite、websockets |
| 計測・転送アプリ | macOSのXcode、Swift / SwiftUI、watchOS 10以降、iOS 17以降 | Apple Watch、ペアリング済みiPhone、Core Motion、HealthKit、WatchConnectivity |
| PCダッシュボード | HTML / CSS / JavaScript | Webブラウザー |
| 機器出力 | Python、Arduino C++ | SwitchBot Curtain 3（HubなしBLEまたはHub経由のAPI）、対応照明、ブザーをつないだマイコン（Bluetooth LEまたはUSB接続。ESP32-S3メイン基板SKHK.DGKproto3の基板上ブザーBZ1で確認）、またはArduino Nano（ATmega328P）と外付けSPPモジュール・ブザー |

[OpenRTM-aist 2.1.0公式ダウンロード](https://openrtm.org/en/download/)

手順書は開発時の構成（Windows、Python 3.13、OpenRTM-aist 2.1.0）を基準にしています。標準型ポートを使う4つのRTCの個別起動と模擬デモは、Python 3.13.17＋OpenRTM-aist 2.1.0と、Python 3.12.3＋OpenRTM-aist 2.0.2の両方で確認しています。 [Pythonの指定方法](docs/setup.md#rtceditor-setup)

## 開発したRTC

4つのRTCを本作品で実装しました。共通基盤にはOpenRTM-aist Python版の `DataFlowComponentBase`、データポート、実行コンテキストを、構成の確認にはOpenRTPのRTSystemEditorを利用します。

| RTC | 役割 |
| --- | --- |
| `WatchDataInputRTC` | WebSocket経由で取り込んだ計測値を記録し、加速度・方位・心拍数・睡眠を個別の出力ポートに渡す |
| `WatchDataAnalyzerRTC` | 50 Hzの周期実行で新規サンプルを評価し、横振り・上下振りの方向と心拍低下の検出結果を出力する |
| `Send` | ジェスチャーの検出結果をSwitchBotの開閉・調光に割り当てる。Curtain 3のBLE制御はHub不要 |
| `ExternalAlarmRTC` | 鳴らす先をRTSystemEditorのコンフィギュレーションで切り替え、BuzzerAlarmを書き込んだマイコンへBluetooth LEかUSBで、Arduino NanoへBluetooth SPPで鳴動を指示するか、iPhone経由でWatchの通知を要求する |

[RTCごとの役割と入出力ポート](docs/setup.md#rtcのデータポート) · [RTC実装](watchrtm/rtc.py)

## Windowsでデモを動かす

1. OpenRTM-aist 2.1.0のPython版をインストールし、`python -c "import OpenRTM_aist, RTC"` が成功することを確認します。
2. リポジトリを取得し、ルートで `Start-Demo-Windows.cmd` を実行します。初回はPython依存パッケージの取得にネット接続が必要です。
3. PCのブラウザーで `http://127.0.0.1:8080/` を開き、計測値と機器コマンドが表示されることを確認します。

デモはApple WatchとSwitchBotなしで再現できます。WebSocketで受信した合成データのうち、心拍とモーションはRTCを通ってカーテンの開閉・照明調光・アラームの模擬出力につながります。睡眠データはSQLiteに保存され、ダッシュボードで集計結果を確認できます。実機テストでは、PCの履歴と実際の鳴動・動作をそれぞれ確認します。

## 関連ドキュメント

- [再現デモと確認項目](docs/demo.md)
- [実機セットアップ、RTCの接続、通信仕様](docs/setup.md)
- [出力RTCの単独起動](docs/standalone-output.md)
- [iPhone・Watch用のXcodeプロジェクト](apple/WatchRTM.xcodeproj/project.pbxproj)
- [マイコン用ブザースケッチ（メイン基板など）](arduino/BuzzerAlarm/BuzzerAlarm.ino) · [手順](docs/setup.md#マイコンのブザーで鳴らすbuzzeralarm)
- [Arduino Nano用スケッチ](arduino/ExternalAlarm/ExternalAlarm.ino)
- [動作確認に使うテスト](tests/)

心拍低下通知は机上実証用です。実証は運転を伴わない環境で行います。
