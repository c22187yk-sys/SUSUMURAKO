# 出力RTCの単独起動

一括ホストを停止し、OpenRTMのネームサーバーを `127.0.0.1:2809` で起動します。リポジトリのルートで、使うRTCに対応するコマンドを実行します。両方を使う場合はそれぞれ別の端末で起動します。

コマンド例は開発時の Python 3.13＋OpenRTM-aist 2.1.0 を基準にしています。Python 3.12.3＋OpenRTM-aist 2.0.2 で試す場合は、`py -3.12` に読み替えてください。 [Pythonの指定方法](setup.md#rtcのデータポート)

```powershell
py -3.13 -m watchrtm.output switchbot --config config.demo.json --rtm-config rtc.nameserver.conf
py -3.13 -m watchrtm.output alarm --config config.demo.json --rtm-config rtc.nameserver.conf
```

`switchbot` は `Send0`、`alarm` は `ExternalAlarmRTC0` を生成します。`--config` で機器出力とSQLiteの保存先を指定します。`config.demo.json` では機器コマンドを模擬実行し、結果を `data/demo.sqlite3` に記録します。`--config` を省略すると、模擬出力で `data/watch.sqlite3` に記録します。実機に送る場合の設定は [実機セットアップ](setup.md#3-switchbotとarduino-nano) を参照してください。

## 解析RTCと接続する

別の端末で [解析RTC](setup.md#解析rtcwatchdataanalyzerrtc) を起動し、RTSystemEditorで同じ名前サービスを開きます。

| 解析RTCの出力 | 接続先 |
| --- | --- |
| `WatchDataAnalyzerRTC0.lateralGesture`（`TimedShort`） | `Send0.curtainCommand` |
| `WatchDataAnalyzerRTC0.verticalGesture`（`TimedShort`） | `Send0.lightCommand` |
| `WatchDataAnalyzerRTC0.heartRateDropDetected`（`TimedBoolean`） | `ExternalAlarmRTC0.alarmCommand` |

出力RTCは、同じ型と値の取り決めに従う他のRTCからも操作できます。各入力ポートが受け付ける値は [RTCのデータポート](setup.md#rtcのデータポート) を参照してください。旧ポート名で保存したRTSystemEditorの接続は、表の入力ポート名で接続し直してください。

出力RTCは標準データ型で命令を受けるため、解析RTC以外の同じ型の出力ポートからも接続できます。各ポートの意味は [接続仕様](setup.md#rtcのデータポート) を参照してください。

`Send` は横振りの正・負を全開・全閉に、上下振りの正・負を出力側の設定 `output.bright_percent`・`output.dim_percent` に変換します。`ExternalAlarmRTC` は心拍低下の検出を受けて鳴動を指示します。

接続は `corba_cdr`・`push`・`flush` を選び、出力RTC、解析RTC、入力側の順に活性化します。模擬出力では、入力側から条件を満たすサンプルを送ると、出力RTCの端末に `simulated` が表示されます。検証後は送信を止め、各端末で Ctrl+C を押します。

Apple Watchへアラームを中継する構成では、`output.watch_alarm: true` と `output.dry_run: false` を設定し、WebSocket受信側とアラームRTCで同じSQLiteファイルを指定します。WebSocket受信側を先に起動してからコマンドを送ると、iPhoneのポーリングで通知待ちの履歴を取得できます。
