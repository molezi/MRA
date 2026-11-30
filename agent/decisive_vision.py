"""Small, bounded NumPy recognizers for the optional decisive pursuit policy.

Coordinates are normalized to 640x360. No OCR misses are treated as deaths.
"""
from pathlib import Path
from functools import lru_cache
import numpy as np


def resize(image, width, height):
    src_h, src_w = image.shape[:2]
    if src_h == height and src_w == width:
        return image.astype(np.uint8, copy=False)
    if src_h == height * 2 and src_w == width * 2:
        out = image[0::2, 0::2].astype(np.uint16)
        out += image[0::2, 1::2]
        out += image[1::2, 0::2]
        out += image[1::2, 1::2]
        out >>= 2
        return out.astype(np.uint8)
    ys = np.linspace(0, src_h - 1, height, dtype=np.float32)
    xs = np.linspace(0, src_w - 1, width, dtype=np.float32)
    y0, x0 = ys.astype(np.int32), xs.astype(np.int32)
    y1 = np.minimum(y0 + 1, src_h - 1)
    x1 = np.minimum(x0 + 1, src_w - 1)
    wy, wx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    result = ((1 - wy) * ((1 - wx) * image[y0[:, None], x0] + wx * image[y0[:, None], x1])
              + wy * ((1 - wx) * image[y1[:, None], x0] + wx * image[y1[:, None], x1]))
    return result.astype(np.uint8)


def normalize(image):
    if image is None or image.ndim != 3 or image.shape[2] != 3:
        return None
    h, w = image.shape[:2]
    if not 1.65 < w / h < 1.9:
        return None
    if h == 360 and w == 640:
        return image.astype(np.uint8, copy=False)
    return resize(image, 640, 360)


@lru_cache(maxsize=1)
def templates():
    with np.load(Path(__file__).with_name('decisive_templates.npz'), allow_pickle=False) as data:
        return {key: data[key].copy() for key in data.files}


@lru_cache(maxsize=64)
def scaled_template(key, width, height):
    return resize(templates()[key], width, height)


@lru_cache(maxsize=64)
def _prepared_template(key, width, height):
    template = scaled_template(key, width, height)
    gray = template.sum(axis=2, dtype=np.float32) * (1.0 / 3.0)
    gray -= gray.mean()
    norm = float(np.sqrt((gray * gray).sum()))
    return gray, norm


@lru_cache(maxsize=128)
def _prepared_template_fft(key, width, height, fh, fw):
    t_zm, _ = _prepared_template(key, width, height)
    return np.fft.rfft2(t_zm[::-1, ::-1], s=(fh, fw))


@lru_cache(maxsize=32)
def _template_red(key, width, height):
    return red_pixels(scaled_template(key, width, height))


def _prepare_image(image):
    gray = image.sum(axis=2, dtype=np.float32) * (1.0 / 3.0)
    h, w = gray.shape
    sat = np.zeros((h + 1, w + 1), dtype=np.float64)
    sat[1:, 1:] = np.cumsum(np.cumsum(gray, axis=0, dtype=np.float64), axis=1)
    sat_sq = np.zeros((h + 1, w + 1), dtype=np.float64)
    gray_f64 = gray.astype(np.float64)
    sat_sq[1:, 1:] = np.cumsum(np.cumsum(gray_f64 * gray_f64, axis=0), axis=1)
    return gray, sat, sat_sq


def _match_fft(gray_fft, fshape, shape, sat, sat_sq, t_fft, h, w, norm):
    H, W = shape
    if H < h or W < w or norm <= 1e-3:
        return 0.0, (0, 0)
    corr = np.fft.irfft2(gray_fft * t_fft, s=fshape)[h - 1:H, w - 1:W]
    win_sum = sat[h:, w:] - sat[:-h, w:] - sat[h:, :-w] + sat[:-h, :-w]
    win_sq = sat_sq[h:, w:] - sat_sq[:-h, w:] - sat_sq[h:, :-w] + sat_sq[:-h, :-w]
    variance = np.maximum(win_sq - (win_sum * win_sum) / float(h * w), 0.0)
    denominator = np.sqrt(variance) * norm
    scores = np.divide(corr, denominator, out=np.zeros_like(variance), where=variance > 1e-3)
    y, x = np.unravel_index(np.argmax(scores), scores.shape)
    return float(scores[y, x]), (int(x), int(y))


def _match_prepared(gray, sat, sat_sq, t_zm, norm):
    h, w = t_zm.shape
    if gray.shape[0] < h or gray.shape[1] < w:
        return 0.0, (0, 0)
    if norm <= 1e-3:
        return 0.0, (0, 0)
    area = float(h * w)
    win_sum = sat[h:, w:] - sat[:-h, w:] - sat[h:, :-w] + sat[:-h, :-w]
    win_sq = sat_sq[h:, w:] - sat_sq[:-h, w:] - sat_sq[h:, :-w] + sat_sq[:-h, :-w]
    variance = np.maximum(win_sq - (win_sum * win_sum) / area, 0.0)
    windows = np.lib.stride_tricks.sliding_window_view(gray, (h, w))
    best, position = -1.0, (0, 0)
    for row in range(0, len(windows), 16):
        part = windows[row:row + 16]
        var_part = variance[row:row + 16]
        corr = np.tensordot(part, t_zm, axes=((-2, -1), (0, 1)))
        denominator = np.sqrt(var_part) * norm
        scores = np.divide(corr, denominator, out=np.zeros_like(var_part), where=var_part > 1e-3)
        y, x = np.unravel_index(np.argmax(scores), scores.shape)
        val = float(scores[y, x])
        if val > best:
            best, position = val, (int(x), int(y + row))
    return best, position


def match(image, template):
    """Normalized correlation, processed in row batches to bound memory."""
    gray, sat, sat_sq = _prepare_image(image)
    t_gray = template.sum(axis=2, dtype=np.float32) * (1.0 / 3.0)
    t_gray -= t_gray.mean()
    norm = float(np.sqrt((t_gray * t_gray).sum()))
    return _match_prepared(gray, sat, sat_sq, t_gray, norm)


def components(mask):
    mask = np.asarray(mask, dtype=bool)
    if not mask.any():
        return
    h, w = mask.shape
    padded = np.zeros((h, w + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    diff = np.diff(padded, axis=1)
    sy, sx = np.nonzero(diff == 1)
    _, ex = np.nonzero(diff == -1)
    n_runs = len(sy)
    if n_runs == 0:
        return

    parent = list(range(n_runs))
    sx_orig = sx.tolist()
    ex_list = ex.tolist()
    min_x = sx_orig.copy()
    max_x = (ex - 1).tolist()
    min_y = sy.tolist()
    max_y = min_y.copy()
    area = (ex - sx).tolist()

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if ra > rb:
            ra, rb = rb, ra
        parent[rb] = ra
        if min_x[rb] < min_x[ra]:
            min_x[ra] = min_x[rb]
        if max_x[rb] > max_x[ra]:
            max_x[ra] = max_x[rb]
        if min_y[rb] < min_y[ra]:
            min_y[ra] = min_y[rb]
        if max_y[rb] > max_y[ra]:
            max_y[ra] = max_y[rb]
        area[ra] += area[rb]

    row_changes = np.flatnonzero(np.diff(sy)) + 1
    row_starts = np.concatenate(([0], row_changes))
    row_ends = np.concatenate((row_changes, [n_runs]))
    row_ys = sy[row_starts].tolist()
    rs_list = row_starts.tolist()
    re_list = row_ends.tolist()

    for k in range(1, len(row_ys)):
        if row_ys[k] != row_ys[k - 1] + 1:
            continue
        i, i_end = rs_list[k - 1], re_list[k - 1]
        j, j_end = rs_list[k], re_list[k]
        while i < i_end and j < j_end:
            if ex_list[i] <= sx_orig[j]:
                i += 1
            elif ex_list[j] <= sx_orig[i]:
                j += 1
            else:
                union(i, j)
                if ex_list[i] < ex_list[j]:
                    i += 1
                else:
                    j += 1

    for i in range(n_runs):
        if parent[i] == i:
            yield min_x[i], min_y[i], max_x[i] - min_x[i] + 1, max_y[i] - min_y[i] + 1, area[i]


def resource_at_ship(image):
    image = normalize(image)
    if image is None:
        return None, {'reason': 'invalid_image'}
    roi = image[50:305, 160:640]
    b = roi[:, :, 0].astype(np.uint16)
    g = roi[:, :, 1].astype(np.uint16)
    r = roi[:, :, 2].astype(np.uint16)
    yellow = (r > 150) & (g > 130) & (b < 145) & (r * 5 > b * 7) & (g * 20 > b * 27)
    ships = [(x + 160, y + 50, w, h) for x, y, w, h, area in components(yellow)
             if 35 <= w <= 100 and 8 <= h <= 35 and area >= 200]
    if len(ships) != 1:
        return None, {'reason': 'ambiguous_ship', 'candidates': ships}
    x, y, w, h = ships[0]; cx, cy = x + w // 2, y + h // 2
    # A node's icon is above and slightly to the right of its ring/ship.
    left, top, right, bottom = max(0, cx - 15), max(0, cy - 95), min(640, cx + 65), cy - 20
    if right - left < 30 or bottom - top < 24:
        return None, {'reason': 'icon_area_clipped', 'ship': ships[0]}
    region = image[top:bottom, left:right]
    score = resource_icon_score(region)
    result = True if score >= .78 else False if score < .55 else None
    return result, {'ship': [int(v) for v in ships[0]], 'resource_score': round(score, 3)}


_RESOURCE_SIZES = (16, 15, 17, 14, 18, 13, 19, 12, 20)


def resource_icon_score(region):
    gray, sat, sat_sq = _prepare_image(region)
    H, W = gray.shape
    use_fft = H >= 24 and W >= 24 and (H - 15) * (W - 15) >= 256
    if use_fft:
        fh = 1 << (H - 1).bit_length()
        fw = 1 << (W - 1).bit_length()
        gray_fft = np.fft.rfft2(gray, s=(fh, fw))
    best = -1.0
    for key in ('resource_box', 'resource_crate'):
        for size in _RESOURCE_SIZES:
            t_zm, norm = _prepared_template(key, size, size)
            if use_fft:
                t_fft = _prepared_template_fft(key, size, size, fh, fw)
                score = _match_fft(gray_fft, (fh, fw), (H, W), sat, sat_sq, t_fft, size, size, norm)[0]
            else:
                score = _match_prepared(gray, sat, sat_sq, t_zm, norm)[0]
            if score > best:
                best = score
                if best >= .78:
                    return best
    return best


def pursuit_dialog(image):
    if image is None:
        return False
    # Require the light supply panel AND both red/blue choices, not just missing flag.
    panel = image[120:215, 200:450]
    p_min = panel.min(axis=2)
    p_max = panel.max(axis=2)
    if ((p_min > 145) & ((p_max - p_min) < 40)).mean() <= .72:
        return False
    red = image[225:250, 180:265]
    if (red[:, :, 2].astype(np.uint16) * 2 > red[:, :, 1].astype(np.uint16) * 3).mean() <= .4:
        return False
    blue = image[225:250, 385:460]
    b0 = blue[:, :, 0].astype(np.uint16)
    b1 = blue[:, :, 1].astype(np.uint16)
    b2 = blue[:, :, 2].astype(np.uint16)
    return bool(((b0 * 10 > b2 * 13) & (b1 > b2)).mean() > .4)


def red_pixels(image):
    b = image[:, :, 0].astype(np.uint16)
    g = image[:, :, 1].astype(np.uint16)
    r = image[:, :, 2].astype(np.uint16)
    return (r > 35) & (r * 2 > g * 3) & (r * 20 > b * 27)


def enemy_flag_detail(image, in_dialog=None):
    """Return an enemy-side flag box, excluding own fleet and the modal."""
    if image is None:
        return None
    red = red_pixels(image[75:350, 320:640])
    if in_dialog is None:
        in_dialog = pursuit_dialog(image)
    if in_dialog:
        red[20:190, :155] = False  # Exclude modal artwork and its red pursuit button.
    best = None
    for cx, cy, w, h, area in components(red):
        if not (4 <= w <= 23 and 6 <= h <= 28 and area >= 18):
            continue
        x, y = cx + 320, cy + 75
        px0, py0 = max(0, x - 5), max(0, y - 5)
        patch = image[py0:min(360, y + h + 5), px0:min(640, x + w + 5)]
        gray, sat, sat_sq = _prepare_image(patch)
        patch_red = None
        for height in (14, 16, 18, 20, 22):
            width = round(height * 25 / 28)
            t_zm, norm = _prepared_template('flag', width, height)
            score, (px, py) = _match_prepared(gray, sat, sat_sq, t_zm, norm)
            if score < .78:
                continue
            if patch_red is None:
                patch_red = red_pixels(patch)
            actual = patch_red[py:py + height, px:px + width]
            expected = _template_red('flag', width, height)
            intersection = int((actual & expected).sum())
            union = int((actual | expected).sum())
            shape = intersection / max(union, 1)
            # Gray edges on enemy outfits must not count as a red flag.
            if shape >= .58 and (best is None or score * shape > best['score'] * best['shape']):
                best = {'box': [int(px0 + px), int(py0 + py), width, height],
                        'score': float(score), 'shape': float(shape)}
    return best


def enemy_flag(image):
    detail = enemy_flag_detail(image)
    return detail['box'] if detail else None


def analyze_flagship(image):
    """One result feeds both the decision and diagnostics; never rerun matching."""
    image = normalize(image)
    if not pursuit_dialog(image):
        return {'status': 'unknown', 'flag': None, 'reason': 'pursuit_dialog_not_confirmed'}
    flag = enemy_flag_detail(image, in_dialog=True)
    if flag:
        return {'status': 'alive', 'flag': flag, 'reason': 'enemy_flag_found'}
    # In the confirmed pursuit screen, the enemy-side flag disappears on sinking.
    # The caller confirms absence on a second fresh screenshot before abandoning.
    # Do not require a pre-battle observation: a fast kill may precede any sample.
    return {'status': 'sunk', 'flag': None, 'reason': 'enemy_flag_absent'}


def flagship_status(image, previous_flag=None):
    return analyze_flagship(image)['status']


def should_pursue(resource, boss, statuses):
    if boss or resource is True:
        return True
    if resource is not False:
        return True
    return not (len(statuses) >= 2 and all(s == 'sunk' for s in statuses))
