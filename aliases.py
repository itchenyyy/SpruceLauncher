"""Common search aliases. Optional local additions use {Chinese name: query}."""
import json
import re
from functools import lru_cache

_PAIRS = """
钠 Sodium
钠扩展 Sodium Extra
钠选项 Reese's Sodium Options
锂 Lithium
磷 Phosphor
氢 Hydrogen
铟 Indium
铷 Rubidium
镁 Magnesium
氪 Krypton
铁氧体磁芯|铁氧体 FerriteCore
现代化修复|现代修复 ModernFix
实体渲染优化|实体剔除 Entity Culling
极速加载 ImmediatelyFast
动态帧率 Dynamic FPS
星光 Starlight
光影|虹膜 Iris Shaders
高清修复 OptiFine
胚钠 Embeddium
着色器 Oculus
更多剔除 More Culling
机械动力|机械动能 Create
机械动力铁路|机械动力蒸汽与铁轨 Steam 'n' Rails
机械动力附加 Create Crafts & Additions
应用能源2|应用能源|ae2 Applied Energistics
精致存储 Refined Storage
通用机械|通用机器 Mekanism
工业时代2|工业时代 Industrial Craft
沉浸工程 Immersive Engineering
热力膨胀 Thermal Expansion
建筑工艺 BuildCraft
末影接口 Ender IO
植物魔法 Botania
血魔法 Blood Magic
新生魔艺 Ars Nouveau
铁魔法 Iron's Spells
巫术学 Eidolon
神秘时代 Thaumcraft
等价交换 ProjectE
匠魂 Tinkers' Construct
拔刀剑 SlashBlade
冰火传说 Ice and Fire
暮色森林|暮色 Twilight Forest
天境 Aether
虚无世界 Advent of Ascension
失落的城市 The Lost Cities
超多生物群系|更多生物群系 Biomes O' Plenty
生物群系丰富 Nature's Spirit
群峦传说 TerraFirmaCraft
地形重塑 Terralith
远视界|遥远的地平线 Distant Horizons
更好的末地 BetterEnd
更好的下界 BetterNether
农夫乐事|农夫乐趣 Farmer's Delight
农夫乐事拓展 Farmer's Respite
厨房烹饪 Cooking for Blockheads
懒人厨房 Cooking for Blockheads
苹果皮 AppleSkin
自然罗盘 Nature's Compass
探险者指南针 Explorer's Compass
旅行地图|旅行者地图|大地图 JourneyMap
小地图|xaero的小地图|赛罗小地图 Xaero's Minimap
世界地图|xaero的世界地图 Xaero's World Map
传送石碑|传送石|路石 Waystones
旅行者背包 Traveler's Backpack
精妙背包|高级背包 Sophisticated Backpacks
精妙存储 Sophisticated Storage
精妙核心 Sophisticated Core
存储抽屉 Storage Drawers
功能性存储 Functional Storage
铁箱子 Iron Chests
铁熔炉 Iron Furnaces
建筑之杖 Construction Wand
连锁采集|连锁挖矿 FTB Ultimine
矿脉挖掘 Vein Mining
一键砍树 FallingTree
树倒 Timber
建筑小帮手 Building Gadgets
投影|蓝图 Litematica
投影打印机 Litematica Printer
创世神|世界编辑 WorldEdit
地皮保护 WorldGuard
地毯 Carpet
灵活放置|改进模组 Tweakeroo
迷你HUD MiniHUD
模组菜单|模组列表 Mod Menu
合成表|物品管理器|物品查询|jei Just Enough Items
粗略的物品|rei Roughly Enough Items
物品管理 EMI
玉|玉石|物品提示 Jade
这里有什么 WTHIT
鼠标手势|鼠标整理 Mouse Tweaks
一键整理 Inventory Profiles Next
背包整理 Inventory Tweaks
键位冲突显示 Controlling
附魔描述 Enchantment Descriptions
盔甲显示 Armor HUD
饱食度 AppleSkin
伤害显示 ToroHealth
血量显示 Neat
墓碑 Corpse
墓碑模组 Gravestone
饰品栏|饰品 Curios API
饰品系统 Trinkets
饰品配件 Accessories
皮肤层3D 3D Skin Layers
更多玩家模型 More Player Models
动作优化 Not Enough Animations
第一人称模型 First-person Model
真实物理 Physics Mod
物品物理 ItemPhysic
真实音效 Sound Physics Remastered
语音聊天|简单语音 Simple Voice Chat
表情动作 Emotecraft
光源|动态光源 LambDynamicLights
缩放 Zoomify
更好的第三人称 Better Third Person
越肩视角 Shoulder Surfing
可配置 Configured
更好的战斗|更好战斗 Better Combat
史诗战斗 Epic Fight
史诗骑士 Epic Knights
斯巴达武器 Spartan Weaponry
僵尸意识 Zombie Awareness
恐怖生物 Lycanites Mobs
突变生物 Mutant Monsters
Alex的生物|更多动物 Alex's Mobs
Alex的洞穴 Alex's Caves
龙之研究 Draconic Evolution
宝可梦|方可梦 Cobblemon
像素精灵 Pixelmon
村民再就业 Easy Villagers
模拟殖民地 MineColonies
建筑方块 Structurize
家具|家具模组 MrCrayfish's Furniture
装饰方块 Supplementaries
凿子 Chisel
雕凿工艺 Chisels and Bits
石头工艺 Chipped
夸克 Quark
精致方块 FramedBlocks
方块小镇 Towns and Towers
地牢浮现 When Dungeons Arise
任务书|任务系统 FTB Quests
任务前置 FTB Library
锦致装饰 Decorative Blocks
帕秋莉手册|帕秋莉 Patchouli
布料配置 Cloth Config
配置界面 YetAnotherConfigLib
架构|跨平台前置 Architectury API
织物前置|织物接口 Fabric API
动画库 GeckoLib
月光库 Moonlight Lib
合成修改 CraftTweaker
魔改 KubeJS
火花|性能分析 spark
区块预生成 Chunky
崩溃助手 Crash Assistant
更好的进度 Better Advancements
物品高亮 Item Highlighter
中文输入|输入法 IMBlocker
自动汉化更新 I18nUpdateMod
资源包优化 Entity Texture Features
实体模型 Entity Model Features
无聊天举报 No Chat Reports
平滑滚动 Smooth Scrolling
高清截图 Fabrishot
光照优化 ScalableLux
林业 Forestry
蜜蜂养殖 Productive Bees
神秘农业 Mystical Agriculture
末影存储 Ender Storage
懒人养殖 Farming for Blockheads
水产养殖 Aquaculture
传送门|沉浸式传送门 Immersive Portals
"""

def norm(value):
    return re.sub(r"[^a-z0-9\u3400-\u9fff]", "", value.casefold())


@lru_cache(maxsize=1)
def names():
    aliases = {}
    for line in _PAIRS.strip().splitlines():
        keys, name = line.split(" ", 1)
        for key in keys.split("|"):
            aliases[key] = name
    return aliases


def dictionary(home):
    pairs = names().copy()
    path = home / "aliases.json"
    if path.is_file():
        try:
            extra = json.loads(path.read_text(encoding="utf-8-sig"))
            pairs.update({k:v for k,v in extra.items() if isinstance(v, str) and k and v})
        except (AttributeError, ValueError, OSError):
            pass
    return pairs


def translate(query, pairs):
    lookup = {norm(k):v for k,v in pairs.items()}
    q = norm(query)
    if q in lookup:
        return lookup[q]
    if re.search(r"[\u3400-\u9fff]", query):
        for key in sorted(lookup, key=len, reverse=True):
            if len(key)>1 and q.startswith(key):
                return lookup[key]+" "+q[len(key):]
        hits = {v for k,v in lookup.items() if q in k}
        if len(hits) == 1:
            return hits.pop()
    return query
