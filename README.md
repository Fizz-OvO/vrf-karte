# VRFカルテ

VALORANT のリプレイファイル（`.vrf`）を読み込んで、自分のプレイを診断する HTML レポートを生成する Windows 向けツールです。

- 勝因・敗因（FB・設置・人数有利/不利の局面別勝敗）
- ストッピング率、HS率、しゃがみ撃ちの癖
- 着弾分布（人体シルエット＋重心）とマップ別の得意/苦手エリア
- 複数の `.vrf` をまとめて解析して、通算・マップ別のサマリーページも生成

## ダウンロード（使うだけならこちら）

[Releases](https://github.com/Fizz-OvO/vrf-karte/releases) から最新の `VRFカルテ_vX.Y.Z.zip` をダウンロードしてください。.NET や Python のインストールは不要です。

## 使い方

1. zip を解凍します（zip の中を開いたままでは動きません）。
2. `.vrf` ファイルを「ここにvrfをドロップ.bat」にドラッグ＆ドロップします。
   - リプレイの保存場所： `%LOCALAPPDATA%\VALORANT\Saved\Demos`
   - 複数ファイルをまとめてドロップすると一括解析され、サマリーページ（`output/index.html`）も生成されます。
3. プレイヤー一覧から自分を選びます。
4. `output/` に生成された HTML をブラウザで開きます。

詳しくは同梱の `使い方.txt` を参照してください。

## プライバシー

このツールは PC 内だけで動作します。リプレイデータや ID を外部へ送信することはありません。ゲームのメモリ読み取りや改変は一切行わず、保存済みの `.vrf` ファイルのみを読み込みます。

## リポジトリの内容

- `app/scripts/` — 解析・レポート生成の Python スクリプト一式（このリポジトリで公開しているソース）
- `ここにvrfをドロップ.bat` / `使い方.txt` — 配布 ZIP のランチャーと手順書
- 配布 ZIP には上記に加えて、`.vrf` パーサー（[ValorantReplayParser](https://github.com/ValorantReplayParser) のビルド）と組み込み Python ランタイムが含まれます。再配布物全体のライセンスは `THIRD_PARTY_LICENSES.txt` を参照してください。

## ライセンス

MIT License（`LICENSE.txt` 参照）。

※ 本ツールは非公式のファンメイドツールであり、Riot Games とは無関係です。Riot Games の承認を受けたものではなく、Riot Games または VALORANT の制作・管理に関わる公式関係者の見解を反映したものでもありません。
