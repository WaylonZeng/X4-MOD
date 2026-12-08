"""X4 关系值换算。

游戏内部关系值 r 在 [-1, 1]，界面上显示的是 -30..30 的对数刻度。
近似公式（|r| >= 0.001 时）：ui = sign(r) * 10 * log10(1000 * |r|)
即 r=0.001→0, r=0.01→10, r=0.1→20, r=1→30。
这是近似值，用于给模型描述关系和计算动作幅度，进游戏后可再校准。
"""
import math

THRESHOLD = 0.001


def ui_from_internal(r: float) -> float:
    if r is None:
        return 0.0
    a = abs(r)
    if a < THRESHOLD:
        return 0.0
    return math.copysign(10.0 * math.log10(1000.0 * a), r)


def internal_from_ui(u: float) -> float:
    if abs(u) < 1e-9:
        return 0.0
    return math.copysign(THRESHOLD * (10.0 ** (abs(u) / 10.0)), u)


def internal_delta_for_ui_change(current_r: float, delta_ui: float) -> float:
    """把“界面上变化 delta_ui 点”换算成内部值的增量。"""
    cur_ui = ui_from_internal(current_r)
    new_ui = max(-30.0, min(30.0, cur_ui + delta_ui))
    return internal_from_ui(new_ui) - internal_from_ui(cur_ui)


def describe(ui: float) -> str:
    if ui <= -25:
        return "死敌"
    if ui <= -10:
        return "敌对"
    if ui < -5:
        return "厌恶"
    if ui < 5:
        return "中立"
    if ui < 10:
        return "友好"
    if ui < 20:
        return "盟友（可以使用该势力的空间站服务）"
    return "极其亲密的盟友"
