"""知识演示夹具（G5）。

D05（知识源白名单/证据等级/冲突规则）未交付前，仅以本夹具驱动检索链路与
G6 联调；全部内容为自写合成中文说明文本（非真实文献摘录），is_demo=true，
禁止作为正式医学依据或进入正式报告。evidence_level 值域为演示占位
（demo-a/demo-b），D05 交付后仅替换数据、结构不变。
"""
from typing import Any

from app.knowledge.local_hash_embedding import LocalHashEmbedding
from app.knowledge.provider import EmbeddingProvider

KNOWLEDGE_VERSION = "demo-knowledge-1"
FIXTURE_SOURCE_NOTE = "HSSM 演示合成文本（非真实文献，待 D05 正式知识源交付后替换）"
DEMO_SOURCE_TYPE = "demo_synthetic"

# 每篇：code / title / system（八大系统之一）/ evidence_level（演示占位）/
# chunks：seq 从 0 连续编号；section 与 page 为合成元数据，供 G6 引用素材展示。
DOCUMENTS: list[dict[str, Any]] = [
    {
        "code": "KD-VASC-TC",
        "title": "总胆固醇与血管健康",
        "system": "vascular",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "总胆固醇是血液中各类脂蛋白所携带胆固醇的总和，是血脂检查中最常见的项目之一。"
                "它通常被用来了解脂质代谢的总体状况，本身并不单独构成任何诊断结论。"
            )},
            {"seq": 1, "page": 2, "section": "代谢机制", "content": (
                "胆固醇主要由肝脏合成，另有一部分来自日常饮食。它参与细胞膜结构与部分激素的合成。"
                "当肝脏合成、肠道吸收与外周清除之间的平衡发生变化时，总胆固醇水平可能随之波动，"
                "这也是其升高机制的常见解释框架。"
            )},
            {"seq": 2, "page": 3, "section": "影响因素", "content": (
                "饮食结构、运动习惯、体重变化、遗传背景以及某些疾病或用药情况，都可能影响总胆固醇"
                "的检测结果。单次检测还会受采血前空腹时间与近期饮食的影响，需动态观察。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "总胆固醇的判读需结合参考范围与其他血脂项目（如低密度脂蛋白胆固醇、高密度脂蛋白"
                "胆固醇、甘油三酯）综合进行，具体医学意见须由医生给出。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-VASC-LDL",
        "title": "低密度与高密度脂蛋白胆固醇的作用差异",
        "system": "vascular",
        "evidence_level": "demo-b",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "脂蛋白是胆固醇与甘油三酯在血液中的运输形式。低密度脂蛋白胆固醇与高密度脂蛋白"
                "胆固醇是血脂报告中并列的两项，方向不同，常被放在一起解读。"
            )},
            {"seq": 1, "page": 2, "section": "生理作用", "content": (
                "低密度脂蛋白一般负责把脂质从肝脏向外周组织运送，高密度脂蛋白则参与把外周组织"
                "的胆固醇运回肝脏处理。两者方向相反，常被分别称为运载与回流通道。"
            )},
            {"seq": 2, "page": 3, "section": "测量与波动", "content": (
                "两类脂蛋白的数值都可能受近期饮食、运动、体重变化与个体生理状态影响。同一个人"
                "不同时间的检测结果存在波动属于常见现象，需结合趋势解读。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "两项指标的判读需由医生结合参考范围与其他心血管风险因素综合进行，健康管理建议"
                "应以医生意见为准。本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-VASC-BP",
        "title": "血压测量与血管弹性",
        "system": "vascular",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "血压反映血液流动对血管壁产生的压力，由收缩压与舒张压两个数值共同描述，"
                "是了解血管状态最常被使用的检查之一。"
            )},
            {"seq": 1, "page": 2, "section": "生理机制", "content": (
                "血管壁的弹性会影响压力波动的缓冲能力。随着年龄与生活方式变化，血管结构可能"
                "发生改变，进而影响血压表现，这也是关注血管弹性的常见原因。"
            )},
            {"seq": 2, "page": 3, "section": "测量注意事项", "content": (
                "测量前的静坐时间、袖带位置、情绪状态、咖啡因摄入与说话都可能影响读数。"
                "单次读数不宜直接下判断，通常需要不同日期多次测量后再作评估。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "血压水平的分级与处理须由医生依据规范流程判断，自我监测数据仅作为参考。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-MET-UA",
        "title": "尿酸代谢途径",
        "system": "metabolic",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "尿酸是嘌呤代谢的终产物之一，主要经肾脏随尿液排出，少部分经肠道排出。"
                "血尿酸水平反映生成与排出之间的平衡状态。"
            )},
            {"seq": 1, "page": 2, "section": "代谢途径", "content": (
                "体内嘌呤既可来自自身细胞代谢，也可来自食物中的嘌呤成分。嘌呤经肝脏代谢转化为"
                "尿酸后进入血液，再由肾脏滤过排出。生成增多或排出减少都会打破平衡，"
                "这是理解尿酸水平变化的常用框架。"
            )},
            {"seq": 2, "page": 3, "section": "影响因素", "content": (
                "高嘌呤饮食、含果糖饮料、饮酒、剧烈运动、脱水状态以及部分药物都可能影响尿酸"
                "水平。检测前的饮食与饮水情况也会带来短期波动。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "尿酸水平的判读与是否需要干预须由医生结合多次检测与临床表现决定。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-MET-GLU",
        "title": "血糖指标与糖化血红蛋白",
        "system": "metabolic",
        "evidence_level": "demo-b",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "空腹血糖反映采血时刻的血糖浓度，糖化血红蛋白反映近一段时间内的平均血糖水平，"
                "两项指标在代谢评估中常被联合使用。"
            )},
            {"seq": 1, "page": 2, "section": "调节机制", "content": (
                "血糖水平由胰岛素与其他调节激素共同维持平衡。进食后血糖升高，胰岛素促进摄取与"
                "储存；空腹时肝脏释放储存的糖以维持水平。调节环节的变化会体现在检测结果上。"
            )},
            {"seq": 2, "page": 3, "section": "测量与波动", "content": (
                "空腹时长、采血时间、近期饮食与应激状态都会影响血糖读数；糖化血红蛋白相对稳定，"
                "但贫血等血液状况可能影响其解读。两项指标宜结合观察。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "血糖相关指标的意义与后续处理须由医生综合判断，单次结果不宜自行解读。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-LIVER-ENZ",
        "title": "肝功能酶学指标的意义",
        "system": "liver",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "肝功能检查中的谷丙转氨酶、谷草转氨酶与γ-谷氨酰转肽酶等酶学指标，常被用来了解"
                "肝细胞的一般状况，是体检报告中最常见的肝功能项目。"
            )},
            {"seq": 1, "page": 2, "section": "酶学意义", "content": (
                "这些酶主要存在于肝细胞内。当肝细胞受损或膜通透性改变时，酶可能进入血液，"
                "使血清水平升高。不同酶的分布与变化模式可为医生提供方向性线索。"
            )},
            {"seq": 2, "page": 3, "section": "影响因素", "content": (
                "剧烈运动、饮酒、部分药物、脂肪肝以及近期疲劳都可能引起酶学指标的波动。"
                "轻度且一过性的变化并不少见，需结合复查趋势与其他检查综合看待。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "酶学指标异常的程度、持续与处理须由医生判断，必要时安排复查或进一步检查。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-LIVER-SYN",
        "title": "胆红素与白蛋白",
        "system": "liver",
        "evidence_level": "demo-b",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "胆红素与白蛋白同属肝功能报告的常见项目：胆红素反映胆色素代谢状态，"
                "白蛋白反映肝脏的蛋白合成能力，两者互为补充。"
            )},
            {"seq": 1, "page": 2, "section": "代谢与合成", "content": (
                "胆红素来自血红蛋白的分解，经肝脏处理后排入胆道；白蛋白则由肝脏持续合成入血。"
                "处理或合成环节的变化，会分别体现在两项指标上。"
            )},
            {"seq": 2, "page": 3, "section": "影响因素", "content": (
                "空腹时间、剧烈运动、饮水不足可能影响胆红素读数；营养状况与部分慢性状态可能"
                "影响白蛋白水平。单项轻度偏离需结合整体情况解读。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "两项指标的判读与是否需要进一步检查由医生决定，报告数值不宜孤立解读。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-ENDO-THY",
        "title": "甲状腺功能与内分泌调节",
        "system": "endocrine",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "甲状腺分泌的激素参与全身能量代谢的调节。甲状腺功能检查通常包含激素水平"
                "与相关抗体等项目，用于了解腺体的工作状态。"
            )},
            {"seq": 1, "page": 2, "section": "调节机制", "content": (
                "甲状腺受垂体分泌的促甲状腺激素调控，形成反馈回路：激素不足时促甲状腺激素"
                "分泌增多，激素过多时则减少。读懂两者的关系有助于理解检测报告。"
            )},
            {"seq": 2, "page": 3, "section": "影响因素", "content": (
                "近期作息、应激、部分药物与补剂都可能影响甲状腺激素水平；采血时间也可能带来"
                "日内波动。异常结果常建议复查后再评估。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "甲状腺功能的判读与是否用药须由专科医生决定，激素类指标不建议自行解读。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-GUT-FIB",
        "title": "肠道菌群与膳食纤维",
        "system": "gut",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "肠道菌群是居住在消化道内的大量微生物群体，参与食物残渣的发酵、部分维生素的"
                "合成以及肠道屏障的维护，是消化健康讨论中的常见主题。"
            )},
            {"seq": 1, "page": 2, "section": "菌群作用", "content": (
                "不同菌群偏好不同的食物成分。膳食纤维可作为有益菌群发酵的底物，发酵产物有助"
                "于维持肠道环境的稳定；菌群结构也会随饮食模式长期变化。"
            )},
            {"seq": 2, "page": 3, "section": "生活方式关联", "content": (
                "膳食种类、进食规律、睡眠与压力状况都与肠道菌群结构相关。逐步增加蔬果与全谷物"
                "摄入、保持规律作息是常被提及的一般性做法。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "与菌群相关的检测解读及个体化建议须由医生或营养专业人员给出。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-IMM-WBC",
        "title": "免疫细胞与炎症指标",
        "system": "immune",
        "evidence_level": "demo-b",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "血常规中的白细胞及其分类、超敏C反应蛋白等指标，常被用来了解免疫系统的"
                "一般活动状态，是感染与炎症讨论中最常用的检查。"
            )},
            {"seq": 1, "page": 2, "section": "免疫机制", "content": (
                "白细胞包含多种细胞类型，各自承担不同的免疫职能。当身体面对感染或组织损伤时，"
                "相关细胞的数量与比例可能发生变化，形成报告中的提示信号。"
            )},
            {"seq": 2, "page": 3, "section": "影响因素", "content": (
                "近期感染、剧烈运动、情绪应激、吸烟与部分药物都可能引起免疫指标波动。"
                "单次轻度偏离需结合症状与复查趋势判断。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "免疫与炎症指标的解读须由医生结合临床表现进行，不应自行推断感染或其他疾病。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-NERVE-SLEEP",
        "title": "睡眠与神经系统",
        "system": "nerve",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "睡眠是神经系统进行修复与整理的重要时段。睡眠时长与质量不仅影响白天的注意力"
                "与情绪，也与多项身体机能的长期维护相关。"
            )},
            {"seq": 1, "page": 2, "section": "神经调节", "content": (
                "睡眠与觉醒由脑内多系统协同调控，存在明显的昼夜节律。光照、作息时间与晚间"
                "行为都会影响这一节律的稳定。"
            )},
            {"seq": 2, "page": 3, "section": "生活方式关联", "content": (
                "规律作息、白天适度光照与运动、睡前减少屏幕使用与咖啡因，是常被提及的"
                "改善睡眠的一般性做法；长期入睡困难应及时就诊。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "睡眠问题的评估与处理须由医生进行，长期严重睡眠障碍不应仅靠自我调整。"
                "本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
    {
        "code": "KD-MUSK-BMD",
        "title": "骨密度与维生素D",
        "system": "musculoskeletal",
        "evidence_level": "demo-a",
        "chunks": [
            {"seq": 0, "page": 1, "section": "概述", "content": (
                "骨密度检查用于了解骨骼的矿物质填充程度，是骨骼肌肉系统健康评估的常见项目；"
                "维生素D则与钙的吸收利用密切相关。"
            )},
            {"seq": 1, "page": 2, "section": "骨骼代谢", "content": (
                "骨骼处于持续的重塑过程：成骨与破骨活动保持动态平衡。随着年龄增长，"
                "平衡可能逐渐偏移；营养、运动与激素状态都会参与调节。"
            )},
            {"seq": 2, "page": 3, "section": "影响因素", "content": (
                "负重运动、钙与维生素D摄入、日晒时间以及整体营养状况都与骨骼健康相关。"
                "长期缺乏活动或日照不足是需要关注的常见情形。"
            )},
            {"seq": 3, "page": 4, "section": "判读与说明", "content": (
                "骨密度结果的分级解读、是否需要补充剂及剂量，须由医生结合个体情况决定，"
                "不建议自行长期大剂量补充。本篇为演示合成文本，不构成医学依据。"
            )},
        ],
    },
]


def build_fixture_rows(
    provider: EmbeddingProvider,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """夹具 → (文档行, 分块行)。分块向量由 Provider 确定性计算，随迁移版本化。

    文档使用显式主键（1..N）保证 chunk 外键可追溯；迁移插入后需重置自增序列。
    embedding 为 list[float]，入库时由 VectorColumn 绑定端序列化。
    """
    doc_rows: list[dict[str, Any]] = []
    chunk_rows: list[dict[str, Any]] = []
    for index, doc in enumerate(DOCUMENTS, start=1):
        doc_rows.append(
            {
                "id": index,
                "title": doc["title"],
                "source_type": DEMO_SOURCE_TYPE,
                "source_name": FIXTURE_SOURCE_NOTE,
                "version": KNOWLEDGE_VERSION,
                "system": doc["system"],
                "evidence_level": doc["evidence_level"],
                "status": "active",
                "is_demo": True,
            }
        )
        vectors = provider.embed_texts([c["content"] for c in doc["chunks"]])
        for chunk, vector in zip(doc["chunks"], vectors, strict=True):
            chunk_rows.append(
                {
                    "document_id": index,
                    "seq": chunk["seq"],
                    "content": chunk["content"],
                    "section": chunk["section"],
                    "page": chunk["page"],
                    "embedding": vector,
                }
            )
    return doc_rows, chunk_rows


__all__ = [
    "DEMO_SOURCE_TYPE",
    "DOCUMENTS",
    "FIXTURE_SOURCE_NOTE",
    "KNOWLEDGE_VERSION",
    "build_fixture_rows",
    "LocalHashEmbedding",
]
