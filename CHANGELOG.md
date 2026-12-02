# 変更の記録

このファイルに、バージョンごとの変更を書きます。書き方は、[Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) を参考にしています。

## [0.1.0] - 2026-12-02

最初の公開です。

### 追加

- クリップボードを見張り、かぎ括弧の中だけを、Irodori-TTS-Server で読み上げる機能（`--full-text` で、全文も読めます）
- GUI 版（`kagikoe-gui`）：小さなランプの窓と、ホットキー（停止、監視のオン・オフ、終了）
- コマンド版（`kagikoe`）
- 自動読み上げの受け口（`--token`、`--recv-port`、`--allow-origin`）と、Chrome の拡張（Muse 専用）
- 声のプリセット `default` と `sample`
- 声が none のときの、乱数の種の固定（`--seed`、既定は 1234）
- 起動引数：`--emoji`、`--no-interrupt`、`--notice-hold`、`--caption`、`--voice`

### 既知の制限

- Windows と、日本語のみを対象にしています。
- 前提ソフト（Irodori-TTS-Server）は、同梱していません。対象は v4-Small です。
- v4.1 MeanFlow は、未検証です。
- 拡張は、Muse 専用です。他のサイトでの利用は、未検証で、自己責任です。
- 新しく作られた実行ファイルが、Windows の Smart App Control に、ブロックされることがあります（`os error 4551`）。
