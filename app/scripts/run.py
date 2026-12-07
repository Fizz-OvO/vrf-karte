"""VRFカルテ - .vrf 解析ランチャー (Windows配布版)

使い方: .vrf ファイルを「ここにvrfをドロップ.bat」にドラッグ＆ドロップする。
- 1ファイル: その試合のダッシュボードを output/<ファイル名>.html に生成する。
- 複数ファイル (バッチモード): 全部を解析し、プレイヤー選択は最初の1回だけ。
  選んだプレイヤーで全試合を集計し、output/index.html に全体サマリー
  (通算・マップ別・勝因敗因・ゾーン分析) を、output/matches/ に各試合の
  ダッシュボードを生成する。選択したプレイヤーが含まれない試合や
  パースに失敗した試合は、理由を表示してスキップし、残りで続行する。
- パーサー: app/parser/CliReader.exe (自己完結 .NET、インストール不要)
- 集計: app/scripts/*.py (組み込み Python 3.12 + NumPy)
- 解析はPC内だけで完結し、外部へデータを送信しない。

開発・検証用: 環境変数 VRF_CLIREADER にコマンド (例: dotnet /path/to/CliReader.dll)
を設定すると、そのコマンドでパースする。--player-ps <番号> で最初の試合の
プレイヤー選択をスキップできる。--subject <UUID> でプレイヤーを subject
指定できる (バッチモードではこちらが確実)。--no-open でブラウザ自動表示をしない。

v1.2: 一度プレイヤーを選ぶと settings.json (ツールと同じフォルダ) に保存され、
次回からは自動でそのプレイヤーが選ばれる。選び直したい場合は settings.json を
削除してから実行する。保存されるのは自分の識別子 (subject) のみで、外部送信はしない。
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

# Windows コンソールで日本語が文字化けしないよう、.bat の chcp 65001 と
# PYTHONUTF8=1 に合わせて stdout/stderr を UTF-8 に統一する。
if os.name == "nt":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(ROOT, "app")
SCRIPTS = os.path.join(APP, "scripts")
PARSER_EXE = os.path.join(APP, "parser", "CliReader.exe")
OUTDIR = os.path.join(ROOT, "output")

CODENAME_MAP = {"Rook": "Corrode", "Plummet": "Summit", "Infinity": "Abyss",
                "Triad": "Haven", "Jam": "Lotus", "Juliett": "Sunset", "Duality": "Bind"}
SCRIPT_STEPS = [
    ("header.py", "ヘッダー読み取り"),
    ("aggregate1.py", "イベント集計 (1/2)"),
    ("aggregate2.py", "イベント集計 (2/2)"),
    ("item_owner.py", "アイテム紐付け"),
    ("compute_metrics2.py", "個人指標の計算"),
    ("compute_macro.py", "ラウンド勝敗・マクロ指標の計算"),
]
KNOWN_BUILDS = ("release-13.09", "release-13.10", "release-13.11")
SETTINGS_PATH = os.path.join(ROOT, "settings.json")


def load_saved_subject():
    """settings.json に保存された自分の subject を返す (なければ None)。"""
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        subject = data.get("subject")
        return subject if isinstance(subject, str) and subject else None
    except Exception:
        return None


def save_subject(subject):
    """選択したプレイヤーの subject を settings.json に保存する。"""
    if not subject:
        return
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as fh:
            json.dump({"subject": subject}, fh, ensure_ascii=False, indent=1)
        log("このプレイヤーを保存しました。次回からは自動で選択されます。")
        log("(選び直したい場合は、ツールと同じフォルダにある settings.json を削除してください)")
    except OSError:
        log("注意: プレイヤーの保存に失敗しました (settings.json が書き込めませんでした)。")


def log(msg):
    print(msg, flush=True)


def fail(msg):
    log(f"[エラー] {msg}")
    raise SystemExit(1)


def run_cmd(cmd, env_extra, step, soft=False, echo=False):
    """コマンドを実行する。soft=True のときは失敗しても例外にせず None を返す。"""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    r = subprocess.run(cmd, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        if soft:
            return None
        log(f"[エラー] {step} に失敗しました (終了コード {r.returncode})")
        tail = (r.stdout.strip() + "\n" + r.stderr.strip()).strip()
        if tail:
            log(tail[-3000:])
        raise SystemExit(1)
    if echo and r.stdout.strip():
        log(r.stdout.strip())
    return r


def codename_build(vrf_path):
    data = open(vrf_path, "rb").read(3000)
    m = re.search(rb"/Game/Maps/([A-Za-z]+)/", data)
    b = re.search(rb"\+Ares-Core\+([A-Za-z0-9.\-]+)", data)
    code = m.group(1).decode() if m else "Unknown"
    build = b.group(1).decode() if b else "?"
    return CODENAME_MAP.get(code, code), build


def cli_command():
    override = os.environ.get("VRF_CLIREADER")
    if override:
        return shlex.split(override)
    return [PARSER_EXE]


class MatchError(Exception):
    """1試合分の処理をスキップする理由を持つ例外 (バッチモード用)。"""


def process_match(vrf_path, stem):
    """パース + 集計スクリプトまでを実行し、(workdir, mapname, build, mp, macro) を返す。

    失敗した場合は MatchError (スキップ理由) を送出する。
    """
    workdir = os.path.join(OUTDIR, stem)
    try:
        os.makedirs(workdir, exist_ok=True)
        os.makedirs(os.path.join(workdir, "export-default"), exist_ok=True)
        match_vrf = os.path.join(workdir, "match.vrf")
        shutil.copyfile(vrf_path, match_vrf)
    except OSError as e:
        raise MatchError(f"作業ファイルの作成に失敗しました ({e.strerror or e})。空き容量不足の可能性があります")

    mapname, build = codename_build(vrf_path)
    log(f"マップ: {mapname} / ビルド: {build}")
    if build not in KNOWN_BUILDS:
        log("注意: 動作確認済みパッチ (13.09〜13.11) 以外の .vrf です。解析に失敗する場合があります。")

    log("リプレイをパースしています...")
    if run_cmd(cli_command() + ["export", match_vrf, "-o",
                                os.path.join(workdir, "export-default"), "-p", "default"],
               None, "リプレイのパース", soft=True) is None:
        raise MatchError("リプレイのパースに失敗しました (対応パッチ外か、ファイルが破損している可能性があります)")
    log("集計しています...")
    env_base = {"VRF_BASE": workdir}
    for script, label in SCRIPT_STEPS:
        log(f"  - {label}...")
        if run_cmd([sys.executable, os.path.join(SCRIPTS, script)], env_base, label, soft=True) is None:
            raise MatchError(f"集計に失敗しました ({label})")
    mp_path = os.path.join(workdir, "metrics_players.json")
    macro_path = os.path.join(workdir, "macro.json")
    if not os.path.exists(mp_path) or not os.path.exists(macro_path):
        raise MatchError("解析に失敗しました (対応パッチ外か、破損している可能性があります)")
    try:
        mp = json.load(open(mp_path, encoding="utf-8"))
        macro = json.load(open(macro_path, encoding="utf-8"))
    except Exception:
        raise MatchError("解析結果の読み込みに失敗しました")
    if not mp:
        raise MatchError("プレイヤーデータを抽出できませんでした (対応パッチ外の .vrf の可能性があります)")
    return workdir, mapname, build, mp, macro


def sorted_players(mp):
    return sorted(mp.items(), key=lambda kv: (kv[1]["team"], -kv[1]["kills"]))


def find_ps_by_subject(mp, subject):
    for ps, m in mp.items():
        if m.get("subject") == subject:
            return int(ps)
    return None


def prompt_select_player(mp, opts):
    """プレイヤーを決定し、(ps, how) を返す。how は 'opt' / 'saved' / 'manual'。

    優先順位: --subject / --player-ps の明示指定 > settings.json の保存済み
    プレイヤー (この試合に含まれている場合) > 一覧からの手動選択。
    """
    if opts.get("subject"):
        ps = find_ps_by_subject(mp, opts["subject"])
        if ps is None:
            fail("指定された --subject のプレイヤーがこの試合に含まれていません。")
        return ps, "opt"
    if opts.get("player_ps"):
        try:
            sel_ps = int(opts["player_ps"])
        except ValueError:
            fail("--player-ps には番号を入力してください。")
        if str(sel_ps) not in mp:
            fail(f"プレイヤー番号 {sel_ps} は存在しません。")
        return sel_ps, "opt"
    saved = load_saved_subject()
    if saved:
        ps = find_ps_by_subject(mp, saved)
        if ps is not None:
            return ps, "saved"
        log("保存されているプレイヤーはこの試合に含まれていませんでした。一覧から選び直してください。")
    players = sorted_players(mp)
    log("プレイヤー一覧 (自分を選んでください):")
    for i, (ps, m) in enumerate(players, 1):
        log(f"  {i}. {m['agent']} (チーム {m['team']})  K{m['kills']}/D{m['deaths']}")
    log("")
    for _ in range(3):
        try:
            n = int(input("自分の番号を入力して Enter を押してください (1-%d): " % len(players)))
        except (ValueError, EOFError, KeyboardInterrupt):
            log("番号を入力してください。")
            continue
        if 1 <= n <= len(players):
            return int(players[n - 1][0]), "manual"
        log(f"1〜{len(players)} の番号を入力してください。")
    fail("プレイヤーが選択されませんでした。")


def build_dashboard(workdir, sel_ps, build, mapname, macro, out_html):
    patch = build.replace("release-", "") if build.startswith("release-") else build
    score = macro["macros"][str(sel_ps)]["matchScore"]  # 選んだプレイヤー視点のスコア
    result = "勝利" if score[0] > score[1] else "敗北" if score[0] < score[1] else "引分"
    badge = f"実データ表示中 — {mapname} / パッチ{patch} / {score[0]}-{score[1]} {result}"
    run_cmd([sys.executable, os.path.join(SCRIPTS, "build_dashboard.py")],
            {"VRF_BASE": workdir, "VRF_OUT": out_html,
             "VRF_PLAYER_PS": str(sel_ps), "VRF_BADGE": badge},
            "ダッシュボード生成")
    return out_html


def open_file(path):
    try:
        os.startfile(path)  # noqa: S606 - Windows のみ
        log("ブラウザで開きました。")
    except Exception:
        log("ブラウザで開けませんでした。上記のパスをブラウザに貼り付けて開いてください。")


def run_single(vrf_path, opts):
    if not os.path.isfile(vrf_path):
        fail(f"ファイルが見つかりません: {vrf_path}")
    if not vrf_path.lower().endswith(".vrf"):
        fail("このファイルは .vrf ではありません。Valorantのリプレイファイル (.vrf) をドロップしてください。")
    stem = os.path.splitext(os.path.basename(vrf_path))[0]
    log(f"解析を開始します: {os.path.basename(vrf_path)}")
    try:
        workdir, mapname, build, mp, macro = process_match(vrf_path, stem)
    except MatchError as e:
        fail(str(e))
    neutral = macro["score"]  # {"Red": n, "Blue": n} (チーム共通の試合スコア)
    log(f"解析完了: {mapname} Red {neutral['Red']}-{neutral['Blue']} Blue")
    log("")
    sel_ps, how = prompt_select_player(mp, opts)
    sel = mp[str(sel_ps)]
    if how == "saved":
        log(f"保存されているプレイヤーとして自動選択しました: {sel['agent']} (K{sel['kills']}/D{sel['deaths']})")
    else:
        log(f"選択: {sel['agent']} (K{sel['kills']}/D{sel['deaths']})")
        if how == "manual":
            save_subject(sel.get("subject"))
    out_html = os.path.join(OUTDIR, stem + ".html")
    log("ダッシュボードを生成しています...")
    build_dashboard(workdir, sel_ps, build, mapname, macro, out_html)
    log("")
    log(f"完了しました: {out_html}")
    if not opts.get("no_open"):
        open_file(out_html)


def run_batch(vrf_paths, opts):
    log(f"バッチモード: {len(vrf_paths)} ファイルを解析します。")
    subject = opts.get("subject")
    results = []   # {"label", "dir", "dashboard"}
    skipped = []   # {"file", "reason"}
    used_stems = set()
    for idx, vrf_path in enumerate(vrf_paths, 1):
        name = os.path.basename(vrf_path)
        log("")
        log(f"===== [{idx}/{len(vrf_paths)}] {name} =====")
        if not os.path.isfile(vrf_path):
            log(f"[スキップ] ファイルが見つかりません: {vrf_path}")
            skipped.append({"file": name, "reason": "ファイルが見つかりません"})
            continue
        if not vrf_path.lower().endswith(".vrf"):
            log("[スキップ] .vrf ファイルではありません")
            skipped.append({"file": name, "reason": ".vrf ファイルではありません"})
            continue
        stem = os.path.splitext(name)[0]
        base_stem, n = stem, 2
        while stem in used_stems:
            stem = f"{base_stem}-{n}"; n += 1
        used_stems.add(stem)
        try:
            workdir, mapname, build, mp, macro = process_match(vrf_path, stem)
        except MatchError as e:
            log(f"[スキップ] {e}")
            skipped.append({"file": name, "reason": str(e)})
            continue
        if subject is None:
            # 最初の成功した試合で1回だけプレイヤー選択を行う
            neutral = macro["score"]
            log(f"解析完了: {mapname} Red {neutral['Red']}-{neutral['Blue']} Blue")
            log("")
            sel_ps, how = prompt_select_player(mp, opts)
            subject = mp[str(sel_ps)].get("subject")
            if not subject:
                fail("選択したプレイヤーの識別情報を取得できませんでした。")
            sel = mp[str(sel_ps)]
            if how == "saved":
                log(f"保存されているプレイヤーとして自動選択しました: {sel['agent']} (K{sel['kills']}/D{sel['deaths']}) — 以後の試合もこのプレイヤーで集計します")
            else:
                log(f"選択: {sel['agent']} (K{sel['kills']}/D{sel['deaths']}) — 以後の試合はこのプレイヤーで集計します")
                if how == "manual":
                    save_subject(subject)
        else:
            sel_ps = find_ps_by_subject(mp, subject)
            if sel_ps is None:
                log("[スキップ] 選択したプレイヤーが含まれていない試合です")
                skipped.append({"file": name, "reason": "選択したプレイヤーが含まれていない試合です"})
                continue
        matches_dir = os.path.join(OUTDIR, "matches")
        os.makedirs(matches_dir, exist_ok=True)
        out_html = os.path.join(matches_dir, stem + ".html")
        log("ダッシュボードを生成しています...")
        build_dashboard(workdir, sel_ps, build, mapname, macro, out_html)
        results.append({"label": stem, "dir": workdir, "dashboard": stem + ".html"})
        log(f"完了: {mapname} のダッシュボードを生成しました")
    log("")
    if not results:
        for s in skipped:
            log(f"  スキップ: {s['file']}: {s['reason']}")
        fail("集計できる試合がありませんでした。")
    manifest = {"subject": subject, "matches": results, "skipped": skipped}
    manifest_path = os.path.join(OUTDIR, "batch_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    log("全体サマリーを生成しています...")
    run_cmd([sys.executable, os.path.join(SCRIPTS, "aggregate_batch.py")],
            {"VRF_BATCH_MANIFEST": manifest_path, "VRF_OUT_DIR": OUTDIR},
            "全体サマリー生成", echo=True)
    index_html = os.path.join(OUTDIR, "index.html")
    log("")
    log(f"完了しました: {index_html}")
    log(f"集計した試合: {len(results)}件 / スキップ: {len(skipped)}件")
    for s in skipped:
        log(f"  スキップ: {s['file']}: {s['reason']}")
    if not opts.get("no_open"):
        open_file(index_html)


def parse_argv(argv):
    """ファイル引数とオプションを分ける (オプションの値がファイルとして混ざらないように)。"""
    files, opts = [], {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--player-ps" and i + 1 < len(argv):
            opts["player_ps"] = argv[i + 1]; i += 2
        elif a == "--subject" and i + 1 < len(argv):
            opts["subject"] = argv[i + 1]; i += 2
        elif a == "--no-open":
            opts["no_open"] = True; i += 1
        elif a == "--batch":
            opts["batch"] = True; i += 1
        elif a.startswith("--"):
            i += 1
        else:
            files.append(a); i += 1
    return files, opts


def main(argv):
    args, opts = parse_argv(argv)
    if not args:
        fail("使い方: .vrf ファイルを「ここにvrfをドロップ.bat」にドラッグ＆ドロップしてください。複数選択してドロップすると、まとめて解析して全体サマリーも作ります。")
    paths = [os.path.abspath(a) for a in args]
    if len(paths) >= 2 or opts.get("batch"):
        run_batch(paths, opts)
    else:
        run_single(paths[0], opts)


if __name__ == "__main__":
    main(sys.argv[1:])
