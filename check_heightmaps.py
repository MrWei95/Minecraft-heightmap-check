#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Minecraft Heightmap 正确性检查脚本（单文件、无第三方依赖，numpy 可选加速）

用法：
    1. 把本文件复制到存档根目录（与 level.dat 同级）
    2. 运行：  python check_heightmaps.py
       （也可以放在任意位置，用 --path 指定存档目录）

顶部三个开关控制要检查的维度，1=检查，0=跳过。
脚本只读存档，不会修改任何世界数据；只会在存档根目录写一个 heightmap_problems.csv。
详细说明见同目录的 check_heightmaps_使用说明.md。

可选参数：
    --path <存档目录>     指定存档根目录（默认=脚本所在目录）
    --workers <N>         并行进程数（默认自动；0=自动）
    --limit <N>           每个维度只检查前 N 个 region（调试用）
    --shard <i> --shards <n>   只处理第 i 片（从 0 开始），用于分机/分片
    --json-out <file>     把本次汇总写成 JSON
    --no-csv / --csv      关闭/开启问题清单 CSV

退出码：0 = 全部正确；1 = 发现问题或读取失败；2 = 不在存档根目录。

大肥鱼编写。
"""

# ======================== 配置区 ========================
CHECK_OVERWORLD = 1   # 检查主世界
CHECK_NETHER = 1      # 检查下界
CHECK_END = 1         # 检查末地

WORKERS = 0           # 并行进程数；0 = 逻辑核数-1（会接近占满 CPU；想留余量请手动设小，如 4/6/8）
WRITE_CSV = 1         # 1 = 把有问题的区块写进 heightmap_problems.csv
PRINT_FIRST = 30      # 每个维度在屏幕上最多列出多少个问题区块
# =================================================================

import csv
import glob
import os
import struct
import sys
import time
import zlib

try:
    import numpy as _np
except Exception:
    _np = None
if os.environ.get("HEIGHTMAP_NO_NUMPY") == "1":
    _np = None

AIR = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}

FLUID_BLOCKS = {
    "minecraft:water", "minecraft:flowing_water", "minecraft:lava", "minecraft:flowing_lava",
    "minecraft:bubble_column", "minecraft:kelp", "minecraft:kelp_plant",
    "minecraft:seagrass", "minecraft:tall_seagrass",
}

IMPLICIT_FLUID = {
    "minecraft:fire_coral", "minecraft:brain_coral", "minecraft:bubble_coral",
    "minecraft:horn_coral", "minecraft:tube_coral",
    "minecraft:dead_fire_coral", "minecraft:dead_brain_coral", "minecraft:dead_bubble_coral",
    "minecraft:dead_horn_coral", "minecraft:dead_tube_coral",
    "minecraft:fire_coral_fan", "minecraft:brain_coral_fan", "minecraft:bubble_coral_fan",
    "minecraft:horn_coral_fan", "minecraft:tube_coral_fan",
    "minecraft:fire_coral_wall_fan", "minecraft:brain_coral_wall_fan",
    "minecraft:bubble_coral_wall_fan", "minecraft:horn_coral_wall_fan",
    "minecraft:tube_coral_wall_fan", "minecraft:sea_pickle",
}

NON_SOLID = {
    "minecraft:torch", "minecraft:wall_torch", "minecraft:soul_torch", "minecraft:soul_wall_torch",
    "minecraft:redstone_torch", "minecraft:redstone_wall_torch",
    "minecraft:stone_button", "minecraft:oak_button", "minecraft:spruce_button",
    "minecraft:birch_button", "minecraft:jungle_button", "minecraft:acacia_button",
    "minecraft:dark_oak_button", "minecraft:mangrove_button", "minecraft:cherry_button",
    "minecraft:bamboo_button", "minecraft:crimson_button", "minecraft:warped_button",
    "minecraft:polished_blackstone_button",
    "minecraft:grass",
    "minecraft:redstone_wire", "minecraft:tripwire", "minecraft:tripwire_hook",
    "minecraft:lever", "minecraft:rail", "minecraft:powered_rail",
    "minecraft:detector_rail", "minecraft:activator_rail",
    "minecraft:vine", "minecraft:glow_lichen", "minecraft:sculk_vein", "minecraft:hanging_roots",
    "minecraft:ladder", "minecraft:cobweb",
    "minecraft:short_grass", "minecraft:fern", "minecraft:tall_grass", "minecraft:large_fern",
    "minecraft:dead_bush", "minecraft:sugar_cane", "minecraft:sweet_berry_bush",
    "minecraft:cave_vines", "minecraft:cave_vines_plant", "minecraft:weeping_vines",
    "minecraft:weeping_vines_plant", "minecraft:twisting_vines", "minecraft:twisting_vines_plant",
    "minecraft:nether_sprouts", "minecraft:warped_roots", "minecraft:crimson_roots",
    "minecraft:big_dripleaf_stem", "minecraft:small_dripleaf", "minecraft:moss_carpet",
    "minecraft:lily_pad", "minecraft:frogspawn",
    "minecraft:brown_mushroom", "minecraft:red_mushroom",
    "minecraft:crimson_fungus", "minecraft:warped_fungus",
    "minecraft:dandelion", "minecraft:poppy", "minecraft:blue_orchid", "minecraft:allium",
    "minecraft:azure_bluet", "minecraft:red_tulip", "minecraft:orange_tulip",
    "minecraft:white_tulip", "minecraft:pink_tulip", "minecraft:oxeye_daisy",
    "minecraft:cornflower", "minecraft:lily_of_the_valley", "minecraft:wither_rose",
    "minecraft:torchflower", "minecraft:sunflower", "minecraft:lilac", "minecraft:rose_bush",
    "minecraft:peony", "minecraft:pitcher_plant", "minecraft:closed_eyeblossom",
    "minecraft:open_eyeblossom",
    "minecraft:oak_sapling", "minecraft:spruce_sapling", "minecraft:birch_sapling",
    "minecraft:jungle_sapling", "minecraft:acacia_sapling", "minecraft:dark_oak_sapling",
    "minecraft:mangrove_propagule", "minecraft:cherry_sapling", "minecraft:pale_oak_sapling",
    "minecraft:bamboo_sapling", "minecraft:wheat", "minecraft:carrots", "minecraft:potatoes",
    "minecraft:beetroots", "minecraft:torchflower_crop", "minecraft:pitcher_crop",
    "minecraft:pumpkin_stem", "minecraft:melon_stem", "minecraft:attached_pumpkin_stem",
    "minecraft:attached_melon_stem", "minecraft:nether_wart", "minecraft:cocoa",
    "minecraft:fire", "minecraft:soul_fire",
    "minecraft:end_rod", "minecraft:amethyst_cluster", "minecraft:small_amethyst_bud",
    "minecraft:medium_amethyst_bud", "minecraft:large_amethyst_bud",
    "minecraft:flower_pot", "minecraft:sea_pickle",
    "minecraft:tube_coral_fan", "minecraft:brain_coral_fan", "minecraft:bubble_coral_fan",
    "minecraft:fire_coral_fan", "minecraft:horn_coral_fan",
    "minecraft:tube_coral_wall_fan", "minecraft:brain_coral_wall_fan",
    "minecraft:bubble_coral_wall_fan", "minecraft:fire_coral_wall_fan",
    "minecraft:horn_coral_wall_fan",
    "minecraft:candle", "minecraft:white_candle", "minecraft:orange_candle",
    "minecraft:magenta_candle", "minecraft:light_blue_candle", "minecraft:yellow_candle",
    "minecraft:lime_candle", "minecraft:pink_candle", "minecraft:gray_candle",
    "minecraft:light_gray_candle", "minecraft:cyan_candle", "minecraft:purple_candle",
    "minecraft:blue_candle", "minecraft:brown_candle", "minecraft:green_candle",
    "minecraft:red_candle", "minecraft:black_candle",
    "minecraft:snow", "minecraft:powder_snow", "minecraft:leaf_litter", "minecraft:wildflowers",
    "minecraft:bush", "minecraft:firefly_bush", "minecraft:pink_petals",
    "minecraft:short_dry_grass", "minecraft:tall_dry_grass",
    "minecraft:fire_coral", "minecraft:brain_coral", "minecraft:bubble_coral",
    "minecraft:horn_coral", "minecraft:tube_coral",
    "minecraft:dead_fire_coral", "minecraft:dead_brain_coral", "minecraft:dead_bubble_coral",
    "minecraft:dead_horn_coral", "minecraft:dead_tube_coral",
    "minecraft:carpet", "minecraft:white_carpet", "minecraft:orange_carpet",
    "minecraft:magenta_carpet", "minecraft:light_blue_carpet", "minecraft:yellow_carpet",
    "minecraft:lime_carpet", "minecraft:pink_carpet", "minecraft:gray_carpet",
    "minecraft:light_gray_carpet", "minecraft:cyan_carpet", "minecraft:purple_carpet",
    "minecraft:blue_carpet", "minecraft:brown_carpet", "minecraft:green_carpet",
    "minecraft:red_carpet", "minecraft:black_carpet",
}

LEAVES = {
    "minecraft:oak_leaves", "minecraft:spruce_leaves", "minecraft:birch_leaves",
    "minecraft:jungle_leaves", "minecraft:acacia_leaves", "minecraft:dark_oak_leaves",
    "minecraft:mangrove_leaves", "minecraft:cherry_leaves", "minecraft:azalea_leaves",
    "minecraft:flowering_azalea_leaves", "minecraft:pale_oak_leaves",
}

HM_KEYS = ["WORLD_SURFACE", "OCEAN_FLOOR", "MOTION_BLOCKING", "MOTION_BLOCKING_NO_LEAVES"]
DIM_CONFIG = {
    "overworld": ("主世界", 24),
    "the_nether": ("下界", 16),
    "the_end": ("末地", 16),
}


# --------------------------------------------------------------------------
# 最小 NBT 读取器（只读）
# --------------------------------------------------------------------------
class _Reader:
    __slots__ = ("b", "p")

    def __init__(self, b):
        self.b = b
        self.p = 0

    def take(self, n):
        if self.p + n > len(self.b):
            raise ValueError("NBT 数据不完整")
        s = self.b[self.p:self.p + n]
        self.p += n
        return s

    def u1(self):
        return self.take(1)[0]

    def i1(self):
        return struct.unpack(">b", self.take(1))[0]

    def u2(self):
        return struct.unpack(">H", self.take(2))[0]

    def i2(self):
        return struct.unpack(">h", self.take(2))[0]

    def i4(self):
        return struct.unpack(">i", self.take(4))[0]

    def i8(self):
        return struct.unpack(">q", self.take(8))[0]

    def f4(self):
        return struct.unpack(">f", self.take(4))[0]

    def f8(self):
        return struct.unpack(">d", self.take(8))[0]

    def s(self):
        return self.take(self.u2()).decode("utf-8", "replace")


def _read_payload(r, tag):
    if tag == 1:
        return r.i1()
    if tag == 2:
        return r.i2()
    if tag == 3:
        return r.i4()
    if tag == 4:
        return r.i8()
    if tag == 5:
        return r.f4()
    if tag == 6:
        return r.f8()
    if tag == 7:
        n = r.i4()
        return list(struct.unpack(">%db" % n, r.take(n)))
    if tag == 8:
        return r.s()
    if tag == 9:
        sub = r.u1()
        n = r.i4()
        return [_read_payload(r, sub) for _ in range(n)]
    if tag == 10:
        out = {}
        while True:
            t = r.u1()
            if t == 0:
                return out
            key = r.s()
            out[key] = _read_payload(r, t)
    if tag == 11:
        n = r.i4()
        return list(struct.unpack(">%di" % n, r.take(4 * n)))
    if tag == 12:
        n = r.i4()
        return list(struct.unpack(">%dq" % n, r.take(8 * n)))
    raise ValueError("未知 NBT tag %d" % tag)


def parse_nbt(data):
    r = _Reader(data)
    if r.u1() != 10:
        raise ValueError("根标签不是 compound")
    r.s()
    return _read_payload(r, 10)


# --------------------------------------------------------------------------
# 区块读取
# --------------------------------------------------------------------------
def read_region_chunks(path):
    """yield (local_x, local_z, root_or_None, error_or_None)"""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except Exception as e:
        yield 0, 0, None, "打开失败: %s" % e
        return
    if len(data) < 8192:
        return
    for i in range(1024):
        loc = struct.unpack_from(">I", data, i * 4)[0]
        if not loc:
            continue
        cx, cz = i % 32, i // 32
        off = (loc >> 8) * 4096
        cnt = loc & 0xFF
        if off + cnt * 4096 > len(data):
            yield cx, cz, None, "区块偏移越界"
            continue
        seg = data[off:off + cnt * 4096]
        length = struct.unpack_from(">I", seg, 0)[0]
        if length < 1 or length > len(seg) - 4:
            yield cx, cz, None, "长度字段异常"
            continue
        comp = seg[4]
        payload = seg[5:4 + length]
        try:
            if comp == 1:
                raw = zlib.decompress(payload, 16 + zlib.MAX_WBITS)
            elif comp == 2:
                raw = zlib.decompress(payload)
            elif comp == 3:
                raw = payload
            else:
                yield cx, cz, None, "外部/未知压缩(%d)" % comp
                continue
            yield cx, cz, parse_nbt(raw), None
        except Exception as e:
            yield cx, cz, None, "解压/解析失败: %s" % e


# --------------------------------------------------------------------------
# 方块 -> 四张高度图谓词
# --------------------------------------------------------------------------
def entry_name_props(entry):
    if isinstance(entry, str):
        return entry, None
    if isinstance(entry, dict):
        if "id" in entry:
            props = entry.get("properties")
            return entry["id"], props if isinstance(props, dict) else None
        if "" in entry:
            return entry[""], None
        if "Name" in entry:
            props = entry.get("Properties")
            return entry["Name"], props if isinstance(props, dict) else None
    return "?", None


def is_non_solid(name):
    if name in NON_SOLID:
        return True
    if name.startswith("minecraft:potted_"):
        return True
    if name.endswith(("_sign", "_banner", "_carpet", "_candle", "_sapling", "_coral",
                      "_coral_fan", "_wall_fan", "_bud", "_shrub")):
        return True
    return name in {
        "minecraft:azalea", "minecraft:flowering_azalea",
        "minecraft:repeater", "minecraft:comparator", "minecraft:scaffolding",
        "minecraft:big_dripleaf", "minecraft:shelf_mushroom",
        "minecraft:cactus_flower", "minecraft:red_shrub",
    }


def is_leaves(name):
    return name in LEAVES or name.endswith("_leaves")


def is_fluid(name, props):
    if props and "waterlogged" in props:
        return props["waterlogged"] == "true"
    return name in FLUID_BLOCKS or name in IMPLICIT_FLUID


def palette_flags(palette):
    """返回 (names, flags)；flags[i]=(ws, of, mb, nl) 0/1"""
    names = []
    flags = []
    for e in palette:
        name, props = entry_name_props(e)
        names.append(name)
        air = name in AIR
        fluid = is_fluid(name, props)
        leaves = is_leaves(name)
        solid = (not air) and (name not in FLUID_BLOCKS) and (not is_non_solid(name))
        ws = 0 if air else 1
        of = 1 if solid else 0
        mb = 1 if (solid or fluid) else 0
        nl = 1 if (mb and not leaves) else 0
        flags.append((ws, of, mb, nl))
    return names, flags


def section_data(sec):
    """返回 (names, flags, indices_or_None)；indices 长度 4096，None 表示单一方块"""
    bs = sec.get("block_states")
    if not bs or "palette" not in bs:
        return None
    names, flags = palette_flags(bs["palette"])
    data = bs.get("data")
    if data is None or len(names) == 1:
        return names, flags, None
    bits = max(4, (len(names) - 1).bit_length())
    per = 64 // bits
    mask = (1 << bits) - 1
    idx = [((data[j // per] >> ((j % per) * bits)) & mask) for j in range(4096)]
    return names, flags, idx


def _flags_any(flags):
    return any(f[0] or f[1] or f[2] or f[3] for f in flags)


def compute_tops_numpy(root, dim):
    min_y = int(root.get("yPos", 0)) * 16
    tops = _np.full((4, 256), min_y - 1, dtype=_np.int32)
    n_sec = DIM_CONFIG[dim][1]
    base = int(root.get("yPos", 0))
    for sec in (root.get("sections") or []):
        sy = sec.get("Y")
        if sy is None or not (base <= sy < base + n_sec):
            continue
        bs = sec.get("block_states")
        if not bs or "palette" not in bs:
            continue
        names, flags = palette_flags(bs["palette"])
        f = _np.array(flags, dtype=_np.uint8)
        if not f.any():
            continue
        data = bs.get("data")
        if data is None or len(names) == 1:
            idx = _np.zeros(4096, dtype=_np.int64)
        else:
            bits = max(4, (len(names) - 1).bit_length())
            per = 64 // bits
            mask = _np.uint64((1 << bits) - 1)
            words = _np.asarray(data, dtype=_np.int64).view(_np.uint64)
            j = _np.arange(4096, dtype=_np.int64)
            idx = ((words[j // per] >> ((j % per).astype(_np.uint64) * _np.uint64(bits))) & mask).astype(_np.int64)
        ff = f[idx]
        y0 = sy * 16
        for t in range(4):
            arr = ff[:, t].reshape(16, 16, 16)
            has = arr.any(axis=0).ravel()
            if not has.any():
                continue
            rel = 15 - _np.argmax(arr[::-1], axis=0).ravel()
            yy = rel + y0
            cur = tops[t]
            upd = has & (yy > cur)
            cur[upd] = yy[upd]
    return [tops[t].tolist() for t in range(4)]


def compute_tops_pure(root, dim):
    min_y = int(root.get("yPos", 0)) * 16
    tops = [[min_y - 1] * 256 for _ in range(4)]
    base = int(root.get("yPos", 0))
    n_sec = DIM_CONFIG[dim][1]
    sections = []
    for sec in root["sections"]:
        sy = sec.get("Y")
        if sy is None or not (base <= sy < base + n_sec):
            continue
        sections.append((sy, sec))
    sections.sort(key=lambda x: -x[0])
    for sy, sec in sections:
        bs = sec.get("block_states")
        if not bs or "palette" not in bs:
            continue
        names, flags = palette_flags(bs["palette"])
        if not _flags_any(flags):
            continue
        data = bs.get("data")
        if data is None or len(names) == 1:
            idx = None
        else:
            bits = max(4, (len(names) - 1).bit_length())
            per = 64 // bits
            mask = (1 << bits) - 1
            idx = [((data[j // per] >> ((j % per) * bits)) & mask) for j in range(4096)]
        y0 = sy * 16
        for j in range(4096):
            f = flags[0 if idx is None else idx[j]]
            if not (f[0] or f[1] or f[2] or f[3]):
                continue
            col = j & 255
            y = y0 + (j >> 8)
            for t in range(4):
                if f[t] and y > tops[t][col]:
                    tops[t][col] = y
    return tops


def compute_tops(root, dim):
    if _np is not None:
        return compute_tops_numpy(root, dim)
    return compute_tops_pure(root, dim)


def decode_heightmap(arr, min_y):
    if len(arr) != 37:
        raise ValueError("long 数不是 37")
    out = []
    for i in range(256):
        wi, off = divmod(i, 7)
        out.append(((arr[wi] >> (off * 9)) & 0x1FF) + min_y - 1)
    return out


# --------------------------------------------------------------------------
# 单区块检查
# --------------------------------------------------------------------------
def check_chunk(root, dim):
    """返回 (kind, detail)
    kind: 'ok' / 'proto' / 'missing' / 'badkeys' / 'mismatch'
    """
    if str(root.get("Status")) != "minecraft:full":
        return "proto", None
    hm = root.get("Heightmaps")
    if hm is None:
        return "missing", None
    if set(hm.keys()) != set(HM_KEYS) or any(len(hm.get(k, [])) != 37 for k in HM_KEYS):
        return "badkeys", None
    min_y = int(root.get("yPos", 0)) * 16
    try:
        stored = [decode_heightmap(hm[k], min_y) for k in HM_KEYS]
        comp = compute_tops(root, dim)
    except Exception as e:
        return "badkeys", str(e)
    bad = 0
    for t in range(4):
        for c in range(256):
            if stored[t][c] != comp[t][c]:
                bad += 1
    if bad:
        return "mismatch", bad
    return "ok", None


# --------------------------------------------------------------------------
# 多进程 worker
# --------------------------------------------------------------------------
def _worker(task):
    dim, path = task
    base_name = os.path.basename(path)
    try:
        parts = base_name[:-4].split(".")
        rx, rz = int(parts[1]), int(parts[2])
    except Exception:
        rx, rz = 0, 0
    res = {
        "dim": dim, "path": path,
        "chunks": 0, "proto": 0, "ok": 0,
        "missing": 0, "badkeys": 0, "mismatch": 0,
        "read_error": 0, "bad_columns": 0,
        "problems": [],
    }

    def add_problem(cx, cz, kind, detail):
        if len(res["problems"]) < 2000:
            res["problems"].append(((rx * 32 + cx) * 16, (rz * 32 + cz) * 16, kind, detail))

    for cx, cz, root, err in read_region_chunks(path):
        if err:
            res["read_error"] += 1
            add_problem(cx, cz, "read_error", err)
            continue
        res["chunks"] += 1
        kind, detail = check_chunk(root, dim)
        if kind == "proto":
            res["proto"] += 1
        elif kind == "ok":
            res["ok"] += 1
        else:
            res[kind] += 1
            if kind == "mismatch":
                res["bad_columns"] += int(detail or 0)
            add_problem(cx, cz, kind, detail)
    return res


def find_region_files(save_root, dim):
    new = os.path.join(save_root, "dimensions", "minecraft", dim, "region")
    if os.path.isdir(new):
        return sorted(glob.glob(os.path.join(new, "*.mca")))
    legacy = {
        "overworld": os.path.join(save_root, "region"),
        "the_nether": os.path.join(save_root, "DIM-1", "region"),
        "the_end": os.path.join(save_root, "DIM1", "region"),
    }[dim]
    if os.path.isdir(legacy):
        return sorted(glob.glob(os.path.join(legacy, "*.mca")))
    return []


def main():
    t0 = time.time()
    args = sys.argv[1:]
    workers = WORKERS
    write_csv = bool(WRITE_CSV)
    limit = 0
    shard, shards = 0, 1
    json_out = None
    save_root = os.path.dirname(os.path.abspath(__file__))
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--workers" and i + 1 < len(args):
            workers = int(args[i + 1]); i += 2; continue
        if a == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1]); i += 2; continue
        if a == "--path" and i + 1 < len(args):
            save_root = os.path.abspath(args[i + 1]); i += 2; continue
        if a == "--shard" and i + 1 < len(args):
            shard = int(args[i + 1]); i += 2; continue
        if a == "--shards" and i + 1 < len(args):
            shards = max(1, int(args[i + 1])); i += 2; continue
        if a == "--json-out" and i + 1 < len(args):
            json_out = os.path.abspath(args[i + 1]); i += 2; continue
        if a == "--no-csv":
            write_csv = False; i += 1; continue
        if a == "--csv":
            write_csv = True; i += 1; continue
        i += 1

    level_path = os.path.join(save_root, "level.dat")
    if not os.path.exists(level_path):
        print("错误：本脚本需要放在存档根目录（与 level.dat 同级）运行。")
        sys.exit(2)

    # 版本提示
    try:
        with open(level_path, "rb") as f:
            raw = f.read()
        if raw[:2] == b"\x1f\x8b":
            raw = zlib.decompress(raw, 16 + zlib.MAX_WBITS)
        _lvl = parse_nbt(raw)
        _data = _lvl.get("Data", _lvl)
        _ver = _data.get("Version") or {}
        ver_name = _ver.get("Name", "?") if isinstance(_ver, dict) else "?"
        dv = _data.get("DataVersion", "?")
        print("存档版本：%s（DataVersion %s）" % (ver_name, dv))
        if dv != 5023:
            print("提示：存档 DataVersion 不是 5023（26.3），高度图格式可能不同，结果仅供参考。")
    except Exception as e:
        print("提示：读取 level.dat 失败（%s），仍继续检查。" % e)

    dims = []
    if CHECK_OVERWORLD:
        dims.append("overworld")
    if CHECK_NETHER:
        dims.append("the_nether")
    if CHECK_END:
        dims.append("the_end")
    if not dims:
        print("三个维度开关都是 0，没有可检查的内容。")
        sys.exit(0)

    print("存档目录：", save_root)
    print("加速库：", "numpy" if _np is not None else "纯 Python（可能较慢）")
    tasks = []
    for dim in dims:
        regs = find_region_files(save_root, dim)
        if limit:
            regs = regs[:limit]
        print("  %s：%d 个 region 文件" % (DIM_CONFIG[dim][0], len(regs)))
        for r in regs:
            tasks.append((dim, r))
    if shards > 1:
        tasks = [t for k, t in enumerate(tasks) if k % shards == shard]
        print("分片：%d/%d，本片 %d 个 region" % (shard + 1, shards, len(tasks)))

    if workers <= 0:
        workers = max(1, (os.cpu_count() or 4) - 1)
    print("并行进程：%d\n" % workers)

    results = []
    if workers == 1:
        for n, task in enumerate(tasks, 1):
            results.append(_worker(task))
            if n % 50 == 0:
                print("  进度 %d/%d  region（%.0fs）" % (n, len(tasks), time.time() - t0), flush=True)
    else:
        import multiprocessing as mp
        ctx = mp.get_context("spawn")
        try:
            with ctx.Pool(processes=workers) as pool:
                for n, res in enumerate(pool.imap_unordered(_worker, tasks, chunksize=1), 1):
                    results.append(res)
                    if n % 50 == 0:
                        print("  进度 %d/%d  region（%.0fs）" % (n, len(tasks), time.time() - t0), flush=True)
        except (PermissionError, OSError) as e:
            print("  多进程不可用（%s），自动改为单进程继续……" % e)
            for n, task in enumerate(tasks, 1):
                results.append(_worker(task))
                if n % 50 == 0:
                    print("  进度 %d/%d  region（%.0fs）" % (n, len(tasks), time.time() - t0), flush=True)

    # ---------------- 汇总输出 ----------------
    print("\n================ 检查结果 ================")
    grand = {"checked": 0, "ok": 0, "problem": 0, "proto": 0, "read_error": 0}
    all_problems = []
    for dim in dims:
        cn, _ = DIM_CONFIG[dim]
        rs = [r for r in results if r["dim"] == dim]
        checked = sum(r["chunks"] for r in rs)
        ok = sum(r["ok"] for r in rs)
        missing = sum(r["missing"] for r in rs)
        badkeys = sum(r["badkeys"] for r in rs)
        mismatch = sum(r["mismatch"] for r in rs)
        read_error = sum(r["read_error"] for r in rs)
        proto = sum(r["proto"] for r in rs)
        problem = missing + badkeys + mismatch
        bad_columns = sum(r["bad_columns"] for r in rs)

        print("\n[%s]" % cn)
        print("  区块总数：%d" % checked)
        print("  其中已完全生成（参与判定）：%d" % (checked - proto))
        print("    正确：%d" % ok)
        print("    有问题：%d" % problem)
        print("      其中 Heightmaps 缺失：%d" % missing)
        print("      其中 键/长度异常：%d" % badkeys)
        print("      其中 数值错误：%d（错误列合计 %d）" % (mismatch, bad_columns))
        if read_error:
            print("  读取失败（区块级，无法判定）：%d" % read_error)
        print("  未完全生成区块（跳过）：%d" % proto)

        grand["checked"] += checked
        grand["ok"] += ok
        grand["problem"] += problem
        grand["proto"] += proto
        grand["read_error"] += read_error

        shown = 0
        for r in rs:
            reg_name = os.path.basename(r["path"])
            for bx, bz, kind, detail in r["problems"]:
                all_problems.append((cn, reg_name, bx, bz, kind, detail))
                if shown < PRINT_FIRST:
                    print("    - %s 方块坐标(%d, %d)：%s %s" % (reg_name, bx, bz, kind, detail or ""))
                    shown += 1

    print("\n[合计]")
    print("  区块总数：%d" % grand["checked"])
    print("  其中已完全生成（参与判定）：%d" % (grand["checked"] - grand["proto"]))
    print("    正确：%d" % grand["ok"])
    print("    有问题：%d" % grand["problem"])
    if grand["read_error"]:
        print("  读取失败：%d" % grand["read_error"])
    print("  未完全生成（跳过）：%d" % grand["proto"])
    print("  耗时：%.1f 秒" % (time.time() - t0))

    if json_out:
        try:
            dim_summary = {}
            for dim in dims:
                cn = DIM_CONFIG[dim][0]
                rs = [r for r in results if r["dim"] == dim]
                dim_summary[dim] = {
                    "chunks": sum(r["chunks"] for r in rs),
                    "ok": sum(r["ok"] for r in rs),
                    "missing": sum(r["missing"] for r in rs),
                    "badkeys": sum(r["badkeys"] for r in rs),
                    "mismatch": sum(r["mismatch"] for r in rs),
                    "proto": sum(r["proto"] for r in rs),
                    "read_error": sum(r["read_error"] for r in rs),
                }
            with open(json_out, "w", encoding="utf-8") as f:
                import json
                json.dump({"shard": shard, "shards": shards, "dims": dim_summary,
                           "totals": dict(grand)}, f, ensure_ascii=False, indent=2)
            print("汇总 JSON 已写入：%s" % json_out)
        except Exception as e:
            print("写 JSON 失败：%s" % e)

    if write_csv:
        out = os.path.join(save_root, "heightmap_problems.csv" if shards == 1 else
                           "heightmap_problems_shard%d.csv" % shard)
        try:
            with open(out, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["维度", "region", "方块X", "方块Z", "问题", "详情"])
                for row in all_problems:
                    w.writerow(row)
            print("\n问题区块清单已写入：%s" % out)
        except Exception as e:
            print("\n写 CSV 失败：%s" % e)

    print("\n完成。")
    return 0 if grand["problem"] == 0 and grand["read_error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
