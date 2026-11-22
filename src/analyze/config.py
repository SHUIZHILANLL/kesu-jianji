"""体检与打标阈值（禁止魔术数散落）。"""

# 低可用：usable 低于此值计入 low_usable_count
USABLE_LOW_THRESHOLD = 0.4

# 「可用贡献镜头」判定：usable >= 此值才计入贡献者覆盖
USABLE_OK_THRESHOLD = 0.4

# underrepresented：有贡献但可用总时长过低
# n≥5 用中位数的该比例；n<5 用均值的该比例
UNDERREP_MEDIAN_RATIO = 0.5  # n >= UNDERREP_MEDIAN_MIN_N
UNDERREP_MEAN_RATIO = 0.5  # n < UNDERREP_MEDIAN_MIN_N
UNDERREP_MEDIAN_MIN_N = 5

# 闭集词表（与 Schema 一致）
WHERE_SET = ("教室", "食堂", "操场", "图书馆", "宿舍", "户外", "礼堂", "其他")
WHAT_SET = (
    "上课",
    "排队",
    "用餐",
    "运动",
    "讨论",
    "行走",
    "空镜",
    "人群",
    "发言",
    "不可用",
    "其他",
)
EMOTION_SET = ("轻松", "紧张", "热闹", "安静", "其他")

# 场景期望（P3 缺失场景检测；fixture 故意不含「图书馆」）
EXPECTED_SCENES_GRADUATION = ("户外", "礼堂", "教室", "操场", "宿舍", "图书馆")
