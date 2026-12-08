"""MD 脚本静态检查（没有游戏和 md.xsd 也能做的部分）。"""
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

MD_DIR = Path(__file__).resolve().parents[1] / "extensions" / "ai_comms" / "md"
FILES = sorted(MD_DIR.glob("*.xml"))

# 已对照 SirNukes Mod Support APIs 源码确认存在的 cue
SIRNUKES = {
    ("Chat_Window_API", "Print"), ("Chat_Window_API", "Register_Command"),
    ("Chat_Window_API", "Reloaded"), ("Chat_Window_API", "Text_Entered"),
    ("Interact_Menu_API", "Add_Action"), ("Interact_Menu_API", "Get_Actions"),
    ("Named_Pipes", "Read"), ("Named_Pipes", "Write"),
    ("Pipe_Server_Host", "Register_Module"), ("Pipe_Server_Host", "Reloaded"),
    ("Simple_Menu_API", "Create_Menu"), ("Simple_Menu_API", "Close_Menu"),
    ("Simple_Menu_API", "Add_Row"), ("Simple_Menu_API", "Make_Text"),
    ("Simple_Menu_API", "Make_EditBox"), ("Simple_Menu_API", "Make_Button"),
    # x4-projects/extensions/sn_mod_support_apis/md/hotkey_api.xml
    ("Hotkey_API", "Reloaded"), ("Hotkey_API", "Register_Action"), ("Hotkey_API", "Register_Key"),
}


# 多语言（2026-11-11）：MD 里玩家能看到的文字都换成了 {98201,编号}，原文在 t/0001-l086.xml。
# 这里把编号换回中文原文再检查，所以下面的测试照旧按中文写。
T_DIR = MD_DIR.parent / "t"
TEXT_PAGE = "98201"


def t_table(lang):
    root = ET.parse(T_DIR / f"0001-l{lang:03d}.xml").getroot()
    page = root.find(f"page[@id='{TEXT_PAGE}']")
    return {int(e.get("id")): (e.text or "") for e in page.findall("t")}


ZH = t_table(86)


def resolve(text):
    return re.sub(r"\{%s,\s*(\d+)\}" % TEXT_PAGE, lambda m: "'" + ZH[int(m.group(1))] + "'", text)


def rd(path):
    return resolve(Path(path).read_text(encoding="utf-8"))


def load(f):
    root = ET.fromstring(rd(f))
    names = {e.get("name") for e in root.iter() if e.tag in ("cue", "library")}
    return root, names


SCRIPTS = {}
for _f in FILES:
    _r, _n = load(_f)
    SCRIPTS[_r.get("name")] = (_f, _r, _n)


def test_actions_script_uses_qualified_globals():
    """2026-11-08 评审 BLOCKER：ai_comms_actions 是独立 mdscript，引用主脚本 Globals 必须写成 md.AI_Comms.Globals.$X。"""
    txt = rd((MD_DIR / "ai_comms_actions.xml"))
    import re
    bad = [ln for ln in txt.splitlines()
           if re.search(r'(?<![\.\w])Globals\.\$(Meeting|TargetRole)', ln)]
    assert not bad, bad


def test_trade_rule_enums_literal():
    """2026-11-08 P1-6b：set_trade_restrictions 的规则值必须是字面量枚举，且不用已废弃的 restricted。"""
    txt = rd((MD_DIR / "ai_comms_fleet.xml"))
    assert "restricted=" not in txt
    assert 'buy="owneronly"' in txt and 'buy="freeforall"' in txt
    assert 'sell="owneronly"' in txt and 'sell="freeforall"' in txt


def test_module_grade_wiring():
    """2026-11-08 P1-7a：模块档次必须用 exact=，并用 rawmoduleloadoutlevel 读回验证。"""
    txt = rd((MD_DIR / "ai_comms_fleet.xml"))
    assert 'set_module_loadout_level object="$it.$station" exact="$it.$level"' in txt
    assert "rawmoduleloadoutlevel" in txt


def test_station_trade_guards():
    """2026-11-08 P1-6a：set_tradeoffers_enabled 的 enabled 必须是字面量 true/false；站务有在建/归属保护。"""
    txt = rd((MD_DIR / "ai_comms_fleet.xml"))
    assert 'set_tradeoffers_enabled object="$it.$station" enabled="true"' in txt
    assert 'set_tradeoffers_enabled object="$it.$station" enabled="false"' in txt
    lines = [ln for ln in txt.splitlines() if "set_tradeoffers_enabled object=" in ln]
    assert lines and all('enabled="true"' in ln or 'enabled="false"' in ln for ln in lines)
    assert "isoperational" in txt


def test_daily_report_wired():
    """2026-11-08 P1-9：每日经营报告要同时有自动 cue（Report_Tick）和 /report 命令入口。"""
    _f, _r, names = SCRIPTS["AI_Comms_Fleet"]
    assert "Report_Tick" in names and "Report_Now" in names and "Report_Build" in names
    # 评审 BLOCKER：Report_Init 必须从启动 Init 里调用，否则 $ReportNext 永远不初始化、自动报告永不触发
    root = _r
    inits = [lib for lib in root.iter("library") if lib.get("name") == "Init"]
    assert inits, "找不到 Init library"
    refs = [e.get("ref") for e in inits[0].iter("include_actions")]
    assert "Report_Init" in refs
    fleet_txt = rd((MD_DIR / "ai_comms_fleet.xml"))
    assert "modules.construction.count" in fleet_txt and "productionmoney gt 0Cr" in fleet_txt
    main = MD_DIR / "ai_comms.xml"
    txt = rd(main)
    assert "'/report'" in txt and "md.AI_Comms_Fleet.Report_Now" in txt


def all_attrs(root):
    for e in root.iter():
        for k, v in e.attrib.items():
            yield e, k, v


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_md_references_resolve(name):
    f, root, local = SCRIPTS[name]
    problems = []
    for e, k, v in all_attrs(root):
        # 跨脚本引用 md.Script.Cue
        for script, cue in re.findall(r"md\.(\w+)\.(\w+)", v):
            if script in SCRIPTS:
                if cue not in SCRIPTS[script][2]:
                    problems.append(f"{e.tag}@{k}: md.{script}.{cue} 不存在")
            elif (script, cue) not in SIRNUKES:
                problems.append(f"{e.tag}@{k}: 未核实的外部 cue md.{script}.{cue}")
        # 本地 ref / cue 属性
        if k in ("ref",) or (k == "cue" and e.tag in ("signal_cue_instantly", "signal_cue", "cancel_cue", "reset_cue")):
            target = v.strip()
            if not target.startswith(("md.", "$", "this", "namespace", "parent", "Globals.")) and target not in local:
                problems.append(f"{e.tag}@{k}: 本地 {target} 不存在")
        # 表里的回调：$cue = X / $callback = X
        for target in re.findall(r"\$(?:cue|callback|on[A-Z]\w*)\s*=\s*([A-Za-z_]\w*)", v):
            if target not in local:
                problems.append(f"{e.tag}@{k}: 回调 {target} 不存在")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_format_placeholder_counts(name):
    """'...%s...%s'.[a, b] 的占位符个数要和参数个数一致。"""
    f, root, _ = SCRIPTS[name]
    problems = []
    for e, k, v in all_attrs(root):
        for m in re.finditer(r"'((?:[^'\\]|\\.)*)'\.\[", v):
            fmt = m.group(1)
            # 找到配对的 ]
            i, depth = m.end(), 1
            while i < len(v) and depth:
                depth += {"[": 1, "]": -1}.get(v[i], 0)
                i += 1
            args = v[m.end(): i - 1]
            # 按顶层逗号数参数
            n_args, depth, quote = (1 if args.strip() else 0), 0, False
            for c in args:
                if c == "'":
                    quote = not quote
                elif not quote:
                    if c in "[({":
                        depth += 1
                    elif c in "])}":
                        depth -= 1
                    elif c == "," and depth == 0:
                        n_args += 1
            n_ph = len(re.findall(r"%s|%\d", fmt))
            if n_ph != n_args:
                problems.append(f"{e.tag}@{k}: '{fmt}' 有 {n_ph} 个占位符，但给了 {n_args} 个参数")
    assert not problems, "\n".join(problems)


def test_lua_events_match():
    """MD 里 raise 的 Lua 事件和监听的 UI 事件，要和 ai_comms.lua 对得上。"""
    lua = rd((MD_DIR.parent / "ui" / "ai_comms.lua"))
    md = "\n".join(rd(f) for f in FILES)
    for ev in set(re.findall(r"raise_lua_event name=\"'(AIComms\.\w+)'\"", md)):
        assert f'RegisterEvent("{ev}"' in lua, ev
    for ctrl in set(re.findall(r"screen=\"'AI_Comms'\" control=\"'(\w+)'\"", md)):
        assert f'"{ctrl}"' in lua, ctrl
    # Lua 发出的每种事件，MD 都有人接
    for ctrl in set(re.findall(r'raise\("(\w+)"', lua)):
        assert f"control=\"'{ctrl}'\"" in md, ctrl


def test_python_module_path_matches():
    md = rd((MD_DIR / "ai_comms.xml"))
    m = re.search(r"'(extensions/ai_comms/python/[\w.]+)'", md)
    assert m and (MD_DIR.parents[2] / m.group(1)).exists()


@pytest.mark.parametrize("name", sorted(SCRIPTS))
def test_non_event_conditions_need_checkinterval(name):
    """只有 check_value 之类非事件条件的 cue，必须带 checkinterval（否则游戏报
    “Found non-event condition, event condition required”，这个 cue 不会工作）。"""
    f, root, _ = SCRIPTS[name]
    problems = []
    for cue in root.iter("cue"):
        cond = cue.find("conditions")
        if cond is None or len(cond) == 0:
            continue
        # check_any 里的第一层也算（例如“序列生成好了”或“被信号”二选一）
        has_event = any(c.tag.startswith("event_") or (c.tag == "check_any" and len(c) and all(x.tag.startswith("event_") for x in c))
                        for c in cond)
        if not has_event and not cue.get("checkinterval") and not cue.get("checktime"):
            problems.append(f"cue {cue.get('name')} 没有事件条件，也没有 checkinterval")
    assert not problems, "\n".join(problems)


def test_cross_script_libraries_use_qualified_includes():
    """跨脚本 include 的 library（md.X.Lib）里，再 include 别的 library 必须写全名 md.X.Y：
    否则按调用方的脚本去找，找不到（2026-11-02 日志：总督调用 Collect_Own 时 Size_Of/Purpose_Of 找不到）。
    同理库里的 Globals.$x 也会变成调用方脚本的 Globals，必须写 md.脚本名.Globals.$x。"""
    import re
    from pathlib import Path
    md_dir = Path(__file__).resolve().parents[1] / "extensions" / "ai_comms" / "md"
    libs = {}
    for f in md_dir.glob("*.xml"):
        s = rd(f)
        script = re.search(r'<mdscript name="(\w+)"', s).group(1)
        for m in re.finditer(r'<library name="(\w+)">(.*?)</library>', s, re.S):
            libs[(script, m.group(1))] = m.group(2)
    bad = []
    seen = set()
    todo = []
    for f in md_dir.glob("*.xml"):
        s = rd(f)
        caller = re.search(r'<mdscript name="(\w+)"', s).group(1)
        for script, lib in re.findall(r'include_actions ref="md\.(\w+)\.(\w+)"', s):
            if script != caller:
                todo.append((script, lib))
    while todo:
        key = todo.pop()
        if key in seen or key not in libs:
            continue
        seen.add(key)
        if re.search(r'(?<![\w.])Globals\.\$', libs[key]):
            bad.append(f"{key[0]}.{key[1]} 里用了不带脚本名的 Globals.$（要写 md.{key[0]}.Globals.$）")
        for ref in re.findall(r'include_actions ref="([\w.]+)"', libs[key]):
            if not ref.startswith("md."):
                bad.append(f"{key[0]}.{key[1]} -> {ref}")
            else:
                _, sc, lb = ref.split(".")
                todo.append((sc, lb))
    assert not bad, bad


def test_gov_auto_toggle_handles_null():
    """2026-11-06 实测：MD 里 null == false 成立，按钮发 null 被当成“设为关”，开关只能关不能开。
    Set_Auto 必须先用 typeof 判断 null；面板/请求里把 null 当“开”。"""
    from pathlib import Path
    md = Path(__file__).resolve().parents[1] / "extensions" / "ai_comms" / "md"
    gov = rd((md / "ai_comms_gov.xml"))
    cue = gov.split('<cue name="Set_Auto"')[1].split("</cue>")[0]
    assert "(typeof $p) == datatype.null" in cue
    assert "$p == true or $p == false" not in cue
    for f in ("ai_comms_ui.xml", "ai_comms.xml"):
        txt = rd((md / f))
        assert "(typeof md.AI_Comms_Gov.Globals.$Auto) == datatype.null" in txt, f
    ui = rd((md / "ai_comms_ui.xml"))
    assert 'name="On_Mode"' in ui and "'/aimode ' + $m" in ui


def test_cv_hiring_filters_and_watchdog():
    """2026-11-08：AI 雇建造船必须只派“能飞到工地”的船，并且给原版卡死状态加自愈。

    背景：ai_comms 的扩建计划全宇宙就近找 NPC 建造船，雇到了 9 跳外 DLC 势力的一艘，
    部署指令后来丢了，建造模块却一直记着“已指派”，导致既不能换船也不能解雇。
    所以 WS_Sequence 雇船时必须过滤：停靠关系、8 跳内、没被别的工地占用；
    另外 CV_Watchdog 每 90 秒检查一遍玩家的建造模块，发现“有指派但没部署指令”就补指令。
    """
    from pathlib import Path
    md = Path(__file__).resolve().parents[1] / "extensions" / "ai_comms" / "md"
    fleet = rd((md / "ai_comms_fleet.xml"))

    ws = fleet.split('<cue name="WS_Sequence">')[1].split('<cue name="WS_Fund">')[0]
    assert 'relation="dock"' in ws  # 只雇允许停靠的势力
    assert 'find_cluster_in_range' in ws and 'maxdistance="8"' in ws  # 只雇 8 跳内的
    assert 'not $c.constructionmodule' in ws  # 跳过被别的工地占用的
    assert 'sortbygatedistanceto="$Station"' in ws  # 没跳门路线的不要
    assert "id=\"'DeployToStation'\"" in ws

    wd = fleet.split('<cue name="CV_Watchdog"')[1].split("</cue>")[0]
    assert '<cue name="CV_Watchdog" instantiate="true" checkinterval="90s">' in fleet
    assert "id=\"'DeployToStation'\"" in wd  # 重下部署指令
    assert 'disengage_construction_vessel' in wd  # 反复修不好就解除指派
    assert 'isdeployedconstructionvessel' in wd and "@$cv.order.id != 'DeployToStation'" in wd and 'not $cvq' in wd



def test_review_20261108_pitfalls():
    """2026-11-08 验收发现的几类坑，别再犯：
    - lookup.faction.{x} 只认序号，不认势力 id；
    - 传给 Lua 的游戏对象不能用 idcode（显示编号，转不成组件 id）；
    - MD 里 null == false，"没给"要用 typeof 判断；
    - 变量设成 null 后 ? 仍为真，会议状态要判断值；
    - /reportoff 要改 AI_Comms_Fleet 脚本里的开关；
    - find_cluster_in_range 的距离表里本星系是 0，要用 ? 判断；
    - 表的字符串键要以 $ 开头。"""
    fleet = rd((MD_DIR / "ai_comms_fleet.xml"))
    main = rd((MD_DIR / "ai_comms.xml"))
    acts = rd((MD_DIR / "ai_comms_actions.xml"))
    allmd = fleet + main + acts
    assert "lookup.faction.{" not in allmd
    for key in ("$ai_comms_sell", "$ai_comms_crew"):
        line = next(l for l in fleet.splitlines() if f'name="player.entity.{key}"' in l)
        assert "idcode" not in line, line
    q = next(l for l in fleet.splitlines() if "$part = 'sellprice'" in l)
    assert "idcode" not in q
    tr = fleet.split('<library name="Plan_Trade_Rule">')[1].split('<library name="Plan_Discount">')[0]
    assert "== null" not in tr and "$buyset" in tr and "$sellset" in tr
    assert "Globals.$Meeting?" not in main and "Globals.$Meeting?" not in acts
    assert "md.AI_Comms_Fleet.Globals.$ReportOn" in main
    assert "$near.{$c.cluster}?" in fleet
    wd = fleet.split('<cue name="CV_Watchdog"')[1].split("</cue>")[0]
    assert "'$' + $cv.idcode" in wd


def test_selftest_wiring():
    """/aitest 游戏内自检：命令接上、每个测试项都有 library、Say_Line 把执行结果交给自检、Lua 有 TestBP。"""
    st = rd((MD_DIR / "ai_comms_selftest.xml"))
    main = rd((MD_DIR / "ai_comms.xml"))
    fleet = rd((MD_DIR / "ai_comms_fleet.xml"))
    lua = rd((MD_DIR.parent / "ui" / "ai_comms.lua"))
    assert "md.AI_Comms_Test.Start" in main and "'/aitest full'" in main
    names = set(re.findall(r"table\[\$n = '(\w+)'", st))
    for n in names:
        assert f"$T.$n == '{n}'" in st, n
    for ref in set(re.findall(r'include_actions ref="(T_\w+)"', st)):
        assert f'<library name="{ref}">' in st, ref
    say = fleet.split('<library name="Say_Line">')[1].split("</library>")[0]
    assert "md.AI_Comms_Test.Globals.$Out" in say
    assert 'RegisterEvent("AIComms.TestBP", L.TestBP)' in lua and 'raise("testbp", r)' in lua
    # 计划条目字段要和 Plan_* 读的一致
    assert "$assignment = @$it.$assignment" in fleet


def test_aitest_round1_fixes():
    """2026-11-08 第一次 /aitest 实测：transfer_money 的 result 会是负数（从站/势力转回玩家）→ 按余额差算；
    MD 里空字符串也算“有值”→ 调出上级 / 停止全部路线要单独判断 ''。"""
    fleet = rd((MD_DIR / "ai_comms_fleet.xml"))
    assert 'result="$paid"' not in fleet and 'result="$soldpaid"' not in fleet
    pc = fleet.split('<library name="Plan_Commander">')[1].split("</library>")[0]
    assert "$cmdid != ''" in pc and '<do_elseif value="@$it.$commander">' not in pc
    rs = fleet.split('<library name="Run_Route_Stop">')[1].split("</library>")[0]
    assert "'%s'.[$it.$shipid] != ''" in rs


def test_command_center_wiring():
    """2026-11-13 M25 指挥中枢：视图、热键、聊天命令、战情简报、广播、独立警报都要接上。"""
    ui = rd((MD_DIR / "ai_comms_ui.xml"))
    main = rd((MD_DIR / "ai_comms.xml"))
    for needle in (
        'cue name="Open_Command"', 'cue name="On_Cmd_Hotkey"', 'cue name="On_Cmd_Call"',
        'cue name="On_Cmd_Action"', 'cue name="Cmd_Tick"', 'cue name="Sitrep"',
        'cue name="Broadcast"', 'cue name="Cmd_Alert"',
        'library name="Scan_Command"', 'library name="Render_Command"',
        "ai_comms_command", "shift ctrl x", "Globals.$CmdScan", "Globals.$CmdAlerts",
        "Escort", "AssignCommander", "assignment.defence",
        "$cp.$fleet.indexof.{$s} != 0", "$m.$ship == $s", "Globals.$Manual.{$s}",
    ):
        assert needle in ui, needle
    # 广播/预备队只看自己的、当前没任务的战舰：别把贸易船、巡逻舰和舰队成员拉走
    assert "primarypurpose == purpose.fight" in ui
    assert "not @$s.commander.exists and not @$s.order.exists" in ui
    assert "not @$rs.order.exists" in ui
    # 空间站问题座数不受面板只显示 3 条的限制
    assert ui.index('name="$cd.$issuecount" operation="add"') < ui.index('value="$cd.$stissues.count lt 3"')
    # 聊天命令入口在通配分支之前
    assert main.index("'/cmd'") < main.index("Globals.$Target and $intext != '/bye'")
    assert "'/sitrep'" in main and "md.AI_Comms_UI.Open_Command" in main and "md.AI_Comms_UI.Sitrep" in main
    assert "'/cictest'" not in main and "AI_Comms_CIC" not in main


def test_unsolicited_events_do_not_open_the_panel():
    """尽量少弹窗：打船、被打、击毁、进敌对星区、汇报都不打开通讯面板。要拍板的计划、索款、委托和总督报批仍打开。"""
    txt = rd(MD_DIR / "ai_comms.xml")
    ui = rd(MD_DIR / "ai_comms_ui.xml")
    gov = rd(MD_DIR / "ai_comms_gov.xml")
    for name in ("Ev_Player_Killed", "Ev_Player_Attacked", "Ev_Player_Hit"):
        assert f'name="{name}"' not in txt
    assert "player_entered_hostile_space" not in txt
    assert "event_player_killed_object" not in txt
    call = re.search(r'<library name="Proactive_Call">.*?</library>', txt, re.S).group(0)
    assert "AI_Comms_UI.Open" not in call
    assert "include_actions ref=\"Proactive_Call\"" not in txt
    report = re.search(r'<cue name="Report_Call".*?</cue>', txt, re.S).group(0)
    assert "ops_report" in report and "market_data" in report
    assert "no popup" in report
    add = re.search(r'<cue name="Add_Line".*?</cue>', ui, re.S).group(0)
    assert "who != 'system' or @Globals.$PanelUp" not in add
    assert "@Globals.$PanelUp" in add
    for cue in ("Set_Plan", "Set_Demand", "Set_Offer"):
        body = re.search(rf'<cue name="{cue}".*?</cue>', ui, re.S).group(0)
        assert "event.param != null" in body
    assert "md.AI_Comms_UI.Open" in gov


def test_governor_funding_is_capped_and_reported_truthfully():
    """2026-11-10 用户：总督说转了运营资金其实没转。自动执行时 staff 一定跑、拨款封顶在“余额 - 底线”、
    按账户实际变化报数；钱不够没做的项要显示给玩家；不花钱的项不受预算限制。"""
    fleet = rd((MD_DIR / "ai_comms_fleet.xml"))
    assert '<set_value name="$it.$cap" exact="$cap"/>' in fleet
    assert '<do_elseif value="$ic le 0Cr or $ic le $budget">' in fleet
    assert "账上钱不够，下面这些没有做" in fleet
    ss = fleet.split('<library name="Staff_Station">')[1].split("</library>")[0]
    assert "$stcapped? and $stcapped" in ss and "$mbefore - player.money" in ss and "一分钱都没转" in ss
