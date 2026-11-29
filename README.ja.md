<p align="center"><img src="https://raw.githubusercontent.com/cosmopig/Vacant/main/docs/assets/vacant-8bit.svg" width="560" alt="VACANT"></p>

<p align="center"><a href="https://github.com/cosmopig/Vacant/blob/main/README.md">English</a> · <a href="https://github.com/cosmopig/Vacant/blob/main/README.zh-TW.md">繁體中文</a> · <b>日本語</b></p>

# Vacant

**コーディングエージェントが「完了」と言ったら、信じる前に Vacant が記録を確かめます。**

Vacant はエージェントにフックし、各ステップ（ツール呼び出し、読んだファイル、変更内容）を署名付きの記録に残します。
エージェントが完了と言った時点で記録だけを見て「ほぼ確実」な問題を探し、同じセッション内で差し戻します（最大 2 回）。
答えが**正しいかどうかは判定しません**。**実モデルでエンドツーエンドに測定したのは pi のみ**（`pi --print`）。
Claude Code・OpenCode・Codex のフックは同じ仕組みですが、スクリプトのモデルでのみ検証しています。

## 1. 動きを見る（10 秒、エージェントもモデルも不要）

```bash
pipx install vacant-network   # "vacant" ではありません（別の PyPI パッケージ）。Python 3.11+、macOS/Linux
vacant demo                   # スクリプトのエージェントがファイルを書かずに完了と言い、Vacant が差し戻す
```

## 2. エージェントにフックする

```bash
vacant install                # 見つかった各エージェントにフックを 1 つ：pi、Claude Code、OpenCode、Codex
vacant adapters               # フックはあるか？バージョンは互換か？
```

pi は新しいパッケージが必要です。旧版（0.73.1、チェックが動かない）の場合：
`npm uninstall -g @mariozechner/pi-coding-agent && npm install -g @earendil-works/pi-coding-agent`。

## 3. プロジェクトのフォルダでいつも通り使う

```bash
cd your-project && pi         # または claude / opencode / codex。~ と / は記録しません
```

契約・設定ファイル・鍵・環境変数は不要です。問題のないターンには一切影響しません。
**差し戻されるもの**（記録上ほぼ確実な場合のみ）：依頼されたファイルが存在しない（プロジェクト外に書かれた・空のままの場合はそう伝える）／記録にない「テスト成功」／
失敗したステップの読み飛ばし／指定したファイルが一度も開かれていない／読んだものに出典のない具体的な値。
**それ以外**はあなた向けの納品メモにだけ書かれ、モデルには送られません。プロジェクトフォルダの外に書かれたファイルもメモに載ります（パスのみ）。

`pi -p` でも差し戻します。`opencode run` は最初のアイドルで終わるため差し戻せず、終了後に一度だけチェックします。
どちらも未解決の項目があれば stderr に 1 行出します（`VACANT_QUIET=1` で無効）。

## 4. 結果を見る

```bash
vacant dashboard --open       # http://127.0.0.1:7790、読み取り専用。Ctrl-C で終了
vacant adapters               # 「last delivery check」が never ではなく時刻になっているはず
```

元に戻す：`vacant uninstall` でフックを外し、`pipx uninstall vacant-network` でパッケージを削除。`~/.vacant` の記録は残ります。

## 正直な限界

- 捕まえるのは「完了と言ったが記録は違う」です。全ステップに根拠のある誤答は捕まえません。
- pi と OpenCode の対話 TUI は小型のローカル実モデル（Qwen2.5-3B、2026-11-29）でもそれぞれ一度動かした：差し戻しはセッション内に表示され、納品メモも書かれた
  （pi はメモの行もセッション内に表示）。Claude Code・Codex の TUI はスクリプトのモデルのみ。小型モデルは差し戻されても直せないことが多い。記録は改ざん検知可能であって改ざん不可能ではありません。

## もっと詳しく

- 完全版 README（設計・計測・研究の経緯）：[日本語](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.ja.md) · [English](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.en.md) ·
  [繁體中文](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.zh-TW.md) · `vacant --help` · MIT
