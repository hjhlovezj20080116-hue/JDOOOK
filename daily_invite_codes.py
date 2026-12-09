# -*- coding: utf-8 -*-
'''
我的助力码 · 每天自动拉取（呆呆面板版）
版本：20261209b

动作：
1. 读 scripts/cache/*_invite.json
2. 写本地文件（面板 scripts 目录）：
     my_invite_codes_latest.md
     cache/invite_reports/助力码_YYYY-MM-DD.md / .txt
3. 【新增】上传到 GitHub 仓库（需面板环境变量 GITHUB_PAT）：
     仓库/分支/路径见下方常量，均可用环境变量覆盖
     - my_invite_codes.json  机器可读，供二次开发脚本拉取
     - my_invite_codes_latest.md     人可读
4. 推一条企微（用 jd_daily.wecom_send，需 JD_WECOM_BOT_KEY）

面板任务命令：task daily_invite_codes.py
建议定时：32 16 * * *

【重要】PAT 只在面板环境变量里设置，绝对不要写进本脚本 —— 本脚本会同步到 GitHub，
写进去等于公开泄露令牌。权限只需 repo（classic 勾 repo 即可）。
'''

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, "cache")
REPORTS = os.path.join(CACHE, "invite_reports")
LATEST = os.path.join(ROOT, "my_invite_codes_latest.md")

# ===== GitHub 上传配置（可用环境变量覆盖）=====
GH_REPO = os.environ.get("INVITE_GH_REPO", "hjhlovezj20080116-hue/JDOOOK")
GH_BRANCH = os.environ.get("INVITE_GH_BRANCH", "main")
GH_JSON_PATH = os.environ.get("INVITE_GH_JSON", "my_invite_codes.json")
GH_MD_PATH = os.environ.get("INVITE_GH_MD", "my_invite_codes_latest.md")
# 兼容常见变量名；面板里任意设一个即可
GH_PAT = (os.environ.get("GITHUB_PAT")
          or os.environ.get("GH_TOKEN")
          or os.environ.get("GITHUB_TOKEN")
          or "")
GH_API = "https://api.github.com"

NAMES = {
    "farm_invite": "东东农场",
    "jdtjnc_invite": "京东特价农场",
    "fish_invite": "捕鱼助力",
    "nygf_invite": "能源工坊",
    "plant_invite": "种豆得豆",
    "qqg_invite": "全球购",
    "xpjb_invite": "新品礼包（已下线）",
    "auction_invite": "京豆拍卖",
}


def log(msg):
    print("[助力码 %s] %s" % (datetime.now().strftime("%H:%M:%S"), msg))


def pull():
    out = []
    if not os.path.isdir(CACHE):
        return out
    for name in sorted(os.listdir(CACHE)):
        if not (name.endswith("_invite.json") and name.startswith((
                "farm_", "jdtjnc_", "fish_", "nygf_", "plant_", "qqg_", "xpjb_", "auction_"))):
            continue
        path = os.path.join(CACHE, name)
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                d = json.load(fh)
        except Exception as exc:
            log("%s 读取失败：%s" % (name, exc))
            continue
        if not isinstance(d, dict) or not d:
            continue
        stem = name[:-5]
        out.append((NAMES.get(stem, stem), stem, d))
    return out


def render(data, now):
    ts = now.strftime("%Y-%m-%d %H:%M:%S")
    pins = sorted({p for _, _, d in data for p in d})
    lines = [
        "# 我的助力码（每天自动拉取）",
        "",
        "- 拉取时间：%s" % ts,
        "- 账号：%s" % ("、".join(pins) if pins else "无"),
        "- 来源：面板 `cache/*_invite.json`",
        "",
        "| 活动 | 助力码 |",
        "|---|---|",
    ]
    for act, _stem, d in data:
        for pin, code in sorted(d.items()):
            safe = str(code).replace("|", "\\|")
            lines.append("| %s | `%s` |" % (act, safe))
    lines += [
        "",
        "## 备注",
        "",
        "- 东东农场 / 京东特价农场共用一个码。",
        "- 能源工坊是三段式 `开放ID|openId|任务ID`。",
        "- 助力码换期会变，这是拉取时刻的快照。",
        "- 面板已关号间自动互助，这些码不会被别的号自动使用。",
        "",
    ]
    return "\n".join(lines)


def render_plain(data):
    lines = []
    for act, _stem, d in data:
        lines.append("### %s" % act)
        for pin, code in sorted(d.items()):
            lines.append("%s = %s" % (pin, code))
        lines.append("")
    return "\n".join(lines)


def render_json(data, now):
    """机器可读格式，供二次开发脚本直接拉取使用。"""
    invites = {}
    by_activity = {}
    for act, stem, d in data:
        invites[stem] = {str(p): str(c) for p, c in d.items() if c}
        by_activity[stem] = sorted({str(c) for c in d.values() if c})
    obj = {
        "updated": now.strftime("%Y-%m-%d %H:%M:%S"),
        "date": now.strftime("%Y-%m-%d"),
        "source": "daidai-panel",
        "repo": GH_REPO,
        "branch": GH_BRANCH,
        "invites": invites,
        "codes_by_activity": by_activity,
        "all_codes": sorted({str(c) for _, _, d in data for c in d.values() if c}),
        "names": {stem: act for act, stem, _ in data},
    }
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def _github_api(method, url, payload=None):
    """调用 GitHub REST API，返回解析后的 JSON。"""
    data = None
    headers = {
        "Authorization": "Bearer " + GH_PAT,
        "Accept": "application/vnd.github+json",
        "User-Agent": "daily-invite-codes",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read().decode("utf-8", "replace")
    return json.loads(raw) if raw else {}


def upload_to_github(path, text, message):
    """上传/更新仓库里的单个文件。返回是否成功。"""
    if not GH_PAT:
        log("未设置 GITHUB_PAT，跳过上传")
        return False
    enc_path = urllib.parse.quote(path, safe="/")
    api = "%s/repos/%s/contents/%s" % (GH_API, GH_REPO, enc_path)
    ref = urllib.parse.quote(GH_BRANCH, safe="")

    # 先取现有文件的 sha（更新必须带 sha，新建则不带）
    sha = None
    try:
        cur = _github_api("GET", api + "?ref=" + ref)
        sha = cur.get("sha")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            log("GitHub 查询 %s 失败：HTTP %s" % (path, exc.code))
            return False
    except Exception as exc:
        log("GitHub 查询 %s 失败：%s %s" % (path, type(exc).__name__, str(exc)[:90]))
        return False

    payload = {
        "message": message,
        "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
        "branch": GH_BRANCH,
    }
    if sha:
        payload["sha"] = sha

    # 网络抖动重试一次
    for attempt in (0, 1):
        try:
            _github_api("PUT", api, payload)
            log("已上传 GitHub：%s（%s）" % (path, GH_BRANCH))
            return True
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:120]
            except Exception:
                pass
            log("GitHub 上传 %s 失败：HTTP %s %s" % (path, exc.code, detail))
            return False
        except Exception as exc:
            if attempt == 0:
                time.sleep(2)
                continue
            log("GitHub 上传 %s 失败：%s %s" % (path, type(exc).__name__, str(exc)[:90]))
            return False
    return False


def notify(md):
    try:
        import jd_daily as jd
        body = "## 我的助力码（%s）\n\n" % datetime.now().strftime("%m-%d %H:%M")
        body += "\n".join(
            "- **%s**：`%s`" % (act, str(code).replace("|", "\\|"))
            for act, _stem, d in pull() for _pin, code in sorted(d.items()))
        body += "\n\n> 完整清单见面板 `my_invite_codes_latest.md`"
        jd.wecom_send(body, "（助力码）")
    except Exception as exc:
        log("企微推送跳过：%s %s" % (type(exc).__name__, str(exc)[:80]))


def main():
    now = datetime.now()
    data = pull()
    if not data:
        log("没找到助力码缓存，检查 cache/*_invite.json")
        return 1

    md = render(data, now)
    os.makedirs(REPORTS, exist_ok=True)
    day = now.strftime("%Y-%m-%d")
    for path, text in (
        (os.path.join(REPORTS, "助力码_%s.md" % day), md),
        (os.path.join(REPORTS, "助力码_%s.txt" % day), render_plain(data)),
        (LATEST, md),
    ):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    log("拉取完成：%d 个活动 -> my_invite_codes_latest.md" % len(data))

    # 上传到 GitHub（可选；没有 PAT 时静默跳过，不影响面板本地流程）
    if GH_PAT:
        stamp = now.strftime("%Y-%m-%d %H:%M")
        json_text = render_json(data, now)
        ok1 = upload_to_github(GH_JSON_PATH, json_text, "chore: 更新助力码数据 %s" % stamp)
        ok2 = upload_to_github(GH_MD_PATH, md, "chore: 更新助力码清单 %s" % stamp)
        if ok1 and ok2:
            log("GitHub 同步完成：https://github.com/%s/blob/%s/%s" % (GH_REPO, GH_BRANCH, GH_JSON_PATH))
        else:
            log("GitHub 同步部分失败，本地文件已生成，不影响使用")
    else:
        log("未设置 GITHUB_PAT，跳过 GitHub 上传（面板环境变量里加 GITHUB_PAT 即可启用）")

    notify(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
