# 桌面/地面视觉标记

`square_target_180mm.usda`：白色方框，内部净宽 180 mm、边线 6 mm、外宽 192 mm。单位米，Z 向上；在支撑平面上方约 0.5 mm 摆放以避免闪烁。无碰撞、无刚体，适合不会随物理动力学运动的视觉目标区；可通过根 Xform 平移。

项目 payload 引用后，使用子 frame `placement_center` 作为目标区域中心；移动根时框和 frame 一起移动。`static` 不表示禁止随机化，只表示无需动力学。SDG 随机化支持 Xform；当前 live_capture 的物体姿态采集使用 RigidPrim，非刚体标记的录制/回放需另行验证或扩展。

新增规格：`square_target_220mm.usda` 净宽 220 mm、外侧边线 4 mm；`square_target_50mm.usda` 净宽 50 mm、外侧边线 2 mm。均有 placement_center、无碰撞。220 mm 框容纳无旋转 50 mm 方块时，中心可采样范围为 XY 各 ±85 mm；50 mm 框用作等尺寸精确放置目标，框的位置采样范围独立定义。
