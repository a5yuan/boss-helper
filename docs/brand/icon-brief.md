# 图标 brief（可直接粘贴给 GPT）

决策依据见 [ADR-0015](../adr/0015-app-icon-and-brand-mark.md)。
这份文件是**给生成模型看的**，不是给人看的说明书 —— 所以它把「不要什么」写得比「要什么」还长。

---

## 0. 一句话定位

> 一个读你浏览器里已经渲染出来的岗位卡、从不向招聘平台发一个请求的求职助手。

**关键词**：锐利 / 只读 / 克制

这三个词是评判标准。任何一版如果看起来「很炫」但不锐利、不像只读、不克制，直接毙。

---

## 1. 图形规格（这是命门，写死）

一块**深墨蓝圆角方形**（squircle，圆角半径约为边长的 22%），里面挖出**一个鹰喙负形**。

- 负形从卡片**右中部向左**切入，收成一个向外的钩尖
- 钩尖是整张图唯一的锐角，其余全部圆角
- 负形上下两片「卡片」不相等：上片厚、下片薄（约 1.4 : 1）
- 内容距底板边缘留 **12% 安全内边距**
- 全图**只有两个形状**：一个正形（卡片）、一个负形（鹰喙）

**不要**画羽毛、不要画鹰头轮廓、不要画眼睛、不要画瞳孔、不要画翅膀。
「是鹰」这件事由**那一钩**独立承担，一旦加上别的部件就不是它了。

---

## 2. 配色

| 角色 | 色值 | 用在哪 |
|---|---|---|
| 底板 / 主色 | `#0E1A2B` | 整块圆角方形 |
| 强调 | `#2DD4A7` | 仅一处：钩尖外沿一道极窄的青绿过渡 |
| 底 | `#FFFFFF` | 画布底色（不是图标的一部分） |

青绿只允许出现**一道**，宽度不超过底板边长的 6%。不许多色、不许虹彩、不许蓝紫渐变。

---

## 3. 禁令（写进负面提示词）

```
no feathers, no realistic eagle head, no eyes, no pupils, no wings,
no text, no letters, no words, no numbers, no watermark,
no 3D, no bevel, no drop shadow, no glossy highlight, no glassmorphism,
no photorealism, no illustration, no multiple colors, no blue-purple gradient,
no thin outlines, no detailed card content (no fake text lines, no avatar dots),
no badge, no ribbon, no shield, no briefcase, no necktie, no hand
```

最后三个（徽章 / 盾牌 / 公文包 / 领带 / 手）是招聘行业图标的陈词滥调，出来一版就俗一版。

---

## 4. 主提示词（第一轮：同构图 4 变体）

> 直接整段粘贴。**一次只要 4 个变体，不要它自己发挥更多。**

```
Design a flat vector app icon for a developer-facing job-hunting assistant.

THE MARK: a dark navy rounded square (squircle, corner radius ≈ 22% of the side)
with exactly ONE negative-space shape cut out of it: a hawk's beak.
The beak enters from the right-middle of the tile and sweeps LEFT, tapering into
a single sharp outward hook at the tip. The upper remaining card is thicker than
the lower one (ratio about 1.4:1). Everything is rounded except that one hook tip.

CONSTRAINTS:
- Exactly two shapes total: one solid tile, one negative-space beak. Nothing else.
- 12% safe padding inside the tile.
- No feathers, no eagle head, no eye, no pupil, no wing, no text, no letters.
- Flat design only: no 3D, no bevel, no shadow, no glossy highlight, no glass effect.
- No outline stroke; shapes are solid fills only.

COLOR: tile #0E1A2B, plus ONE narrow teal accent (#2DD4A7) along the hook tip,
no wider than 6% of the tile side. White background around the icon.

OUTPUT: a single image containing a 2x2 grid of FOUR variants of the same mark,
all identical in color and style, differing only in:
  A) beak angle (more horizontal vs. angled down)
  B) tile corner radius (20% vs. 25%)
  C) proportion of upper vs. lower card
  D) amount of negative space / depth of the cut
No labels, no captions, no text on the image. Flat, crisp, vector-clean edges,
as if exported from Illustrator. Square 1:1, high resolution.
```

**挑版标准**：缩到 16px 看一眼，还能认出「一块深色底 + 一道缺口」的那版赢。
在 1024 下好看但在 16 下糊成方块的，一律不要。

---

## 5. 第二轮（改图 / 精修）

拿到选中那版后，用**单版提示词**重出，把它变成干净的母版：

```
Take variant [X]. Redraw it as a single icon, centered, on a pure white square canvas.
Keep: the tile silhouette, the beak negative shape, the exact colors #0E1A2B and #2DD4A7.
Fix: make the beak's inner curve a perfect circular arc, make the hook tip the only sharp
angle in the image, keep 12% margin. Remove any gradient noise, any soft edge, any texture.
Output one clean flat icon, no grid, no text, 1:1.
```

再要一版**纯色版**（无青绿，只验形状）和一版**反白版**（白底墨蓝形）验证承重：

```
Same icon, monochrome: single color #0E1A2B on white, no teal accent.
```

---

## 6. 透明版（无底板）

```
Same beak negative-space concept, but WITHOUT the square tile.
Output only the silhouette of a job card with a hawk-beak notch cut into its right edge:
a rounded rectangle, floating, no background tile, no border.
Fill #0E1A2B with one narrow teal #2DD4A7 edge along the notch.
Transparent background, flat vector, 1:1, single mark, no text.
```

---

## 7. 字标（单独一轮，别和图标混在一起出）

```
Design a typographic wordmark: "BOSS-Helper" in a heavy geometric sans-serif,
tight tracking, uppercase. One single modification: in the first word, the letter O
is transformed — its right side extends outward and tapers into a small hawk-beak
hook, same angle as the icon's beak. The letter must still read as O.
Everything else is a clean, normal geometric sans. Flat, single weight,
dark navy #0E1A2B on white, one teal #2DD4A7 accent on the hook only.
No other decoration, no icon, no tagline, no shadow. Horizontal, wide format.
```

**提醒**：GPT 出的字标字形一定不可控，这一版最终要人工重画矢量，生成结果只当方向参考。

---

## 8. 验收（按 16px 判，不按 1024 判）

- [ ] 1024 → 16px，仍能看出「一块底 + 一道缺口」
- [ ] 转灰度后，卡片与鹰喙边界仍可分
- [ ] 单色版不依赖青绿也成立
- [ ] 反白版在白底上不散
- [ ] 和 Windows 任务栏里的一堆图标并排，不糊进背景
- [ ] 不像 BOSS 直聘的商标、不像任何招聘网站 logo
- [ ] 没有出现羽毛/眼睛/公文包/领带/手

---

## 9. 交付规格

| 文件 | 尺寸 / 格式 | 用途 |
|---|---|---|
| `icon-tile-1024.png` | 1024² | 底板版母版 |
| `icon-tile-256.png` / `-48` / `-32` / `-16` | 各档 | exe、favicon |
| `icon-bare-1024.png` | 1024²，透明底 | README 头图、深色 UI |
| `icon-mono.svg` | 矢量 | 单色 / 反白 |
| `wordmark.svg` | 横向 | README、网页 |

生成物只当**方向稿**：目标分辨率、圆角半径、色值都靠脚本落库，不靠模型。
16/32/48/256 四档打包回 `boss_helper.ico`（`build_exe.py`、`boss.spec` 已引用）。

---

## 10. v2 提示词（当前版本 —— 用这一节，第 4 节作废）

v1 实测失败（2026-12-10，GPT 出图 + 本地手绘复现各一次），四条硬伤：

| 现象 | 原因 | v2 的改法 |
|---|---|---|
| 四格几乎一模一样 | 「differing only in A/B/C/D」信息量太低，模型直接复制 | 每格给**两组具体数值**（口高 / 深度），并写「两格看起来一样就重画」 |
| 缺口读成逗号 / C / 被咬一口 | 缺口又长又细、通向右边缘，必然是「缺口」语义 | 写明**尖端必须垂到下唇线以下**，并禁掉 C / 逗号 / 叶子 / 纸飞机 的读法 |
| 「鹰喙」全靠猜 | 只说了 "hawk's beak"，没给比例 | 口高、深度、厚薄都用**百分比**写死 |
| 青绿成了尖端的一个光点 | 说 "along the hook tip" 被理解成「尖端」 | 改成「贴着上脊的一条细线，到右边缘前收细消失」 |

```
A flat vector app icon, 1:1, on white.

SUBJECT: a solid dark navy rounded-square tile, with ONE negative-space shape cut out
of it that must read as a HAWK BEAK in profile, facing LEFT.

GEOMETRY — follow these numbers exactly:
- Tile side = 100 units. Corner radius = 22 units. Inner safe margin = 12 units all round.
- The beak opens onto the RIGHT edge of the tile; its mouth there is 22 units tall.
- It reaches LEFT for 55 units and tapers to a single sharp tip.
- The upper ridge is a long, gently convex line.
- CRITICAL: the tip drops so that it ends BELOW the line of the lower lip —
  the beak visibly hooks downward. A tip sitting at mid height is wrong.
- The underside runs from the tip back up to the right edge, bowed upward,
  so the base is thick and the hook is thin.
- Only ONE sharp corner may exist in the whole image: that tip.

COLOR: exactly two. Tile #0E1A2B. One teal #2DD4A7 hairline, 2 units wide, running along
the upper ridge of the beak and tapering to nothing before it reaches the right edge.
It is a line, NOT a dot and NOT a glow at the tip.

WRONG — if any of these appear, discard and redraw:
- the notch reads as the letter C, a comma, a leaf, a paper plane, a swoosh, or a bite
- the notch is a ribbon of uniform width with no taper
- the tip points left or up, or sits at mid height
- feathers, an eye, a pupil, a wing, a bird head outline, any text or letter
- 3D, bevel, drop shadow, gloss, glass, gradient mesh, texture, glow
- teal as a dot, a ring, or a glow

OUTPUT: one image, a 2x2 grid, FOUR variants whose SILHOUETTES are obviously different
at thumbnail size — not four copies of one idea:
  A) mouth 18 units tall, reaches left 70 units — long and slender
  B) mouth 26 units tall, reaches left 45 units — short and stout
  C) medium, and the tip hooks sharply down past the lower lip
  D) medium, and the underside is deeply scooped under the hook
If any two quadrants look alike, redraw the whole image.
No labels, no captions, no text anywhere. Crisp vector edges, flat fills only.
```

**改图（选出一版后，重出干净母版）**

```
Redraw the selected variant as ONE icon, centered on a pure white square canvas.
Keep the tile silhouette, the beak negative shape, and exactly #0E1A2B / #2DD4A7.
Fix: the beak's ridge and underside must be smooth single curves (no wobble);
the hook tip is the only sharp angle; keep the 12% margin; remove every gradient,
soft edge, texture and glow. One flat icon, no grid, no text, 1:1.
```

### 一个必须先接受的现实

本地实测（手绘三版 + 缩档到 16px）：**任何内部负形在 16px 都会退化成一块白斑。**
不论封闭喙、开放喙、还是肥喙，16px 下都认不出「鹰」。

所以验收口径改成两档：

- **32px**：能看出「一块深色底 + 一个喙形缺口」→ 这版算通过
- **16px**：只要求「不是一团糊、和旁边图标区分得开」→ 不强求认形

如果一定要 16px 也认得出鹰，唯一的路是改**轮廓**（把方块的一个角做成尖刺 / 把右边缘咬一口），
而不是在方块内部挖形状。那条路会牺牲「圆角方块」这个应用图标的通用底板，是另一个决定。

---

## 11. 精修（基于实拍第 2 版，2026-12-10）

v2 出图后，四版缩档实测：**32px 能看出「方块 + 一道白色弧切」，但读成 C / 微笑；
16px 只剩块 + 缺口，青绿完全消失。** 形已经出来了，还差「三角块」这个关键质感。

四版里选 **第 2 版**当底：尖端最干净、青绿最细、没有第 3 版那种「滑块」感。

```
Take this icon as the base and redraw it once, cleanly, on a pure white canvas.

KEEP: the navy tile #0E1A2B with 22% corner radius, the beak notch opening onto the
right edge, the teal #2DD4A7 line along the beak's ridge.

CHANGE these four things:
1. Make the beak read as a BEAK, not a slice. The upper ridge must stay nearly level for
   the first 60% of its length, then drop steeply in the last 40%. The underside must rise
   quickly from the tip. Result: a solid triangular mass with a thin downward hook —
   NOT a ribbon of even width.
2. The tip must hang DOWN, not curl back up. No comma tail. The lowest point of the beak
   is the tip itself.
3. Thin the teal to a hairline (about 1.5% of the tile side) and stop it before the tip —
   it must NOT wrap around the tip or form a bead. No gloss, no glow.
4. Give the lower card a slight upward swell toward the tip (like a bird's lower jaw),
   but keep it a single smooth curve, not a bump.

Do not add: feathers, eyes, text, gradient, shadow, texture, outline stroke.
Flat fills only. One icon, no grid, centered, 1:1.
```

### 为什么是这四条

- **等宽带子 = 刀痕**。喙的辨识点全在「上脊先平后陡 + 下缘急收」形成的三角块，两条线平行就废了。
- **尖端往上卷 = 逗号**。往上卷是标点，往下垂才是喙。
- **青绿绕尖成球 = 高光/金属反光**，一眼假。它只能是脊线上的一段细线，到尖前收掉。

---

## 12. 定稿方向：闭合鹰头（2026-12-10，用户拍板）

**决策：图标只承担「鹰头」，不再追求「鹰喙负形切岗位卡」。**

理由是实测出来的，不是偏好：
- 负形缺口三轮都读成 C / swoosh / 被咬一口 —— 开口通到边缘的缺口，语义上永远是「缺口」；
- 白带 + 一个点（第二版正形）在 32px 读成磁带 / 卡尺 —— 因为头没有闭合，颅骨不存在；
- **闭合的圆形颅骨 + 一个突出的喙 + 一只点眼**，是唯一在 32px 还能成立的结构。

代价：图标不再字面表达「岗位卡」。卡片这层意思交给名字和界面去讲。
32px 下「鸟」和「卡」不可能同时读出来，必须二选一，选可读性。

### 提示词（v4，当前版本）

```
A flat vector app icon, 1:1, white background.

SUBJECT: a navy #0E1A2B rounded-square tile (corner radius 22%), containing ONE white
positive shape: a hawk's HEAD in profile, facing LEFT.

GEOMETRY (tile = 100 units):
- The head is a CLOSED form: a rounded skull, 46 units wide x 40 units tall, centred
  slightly above the tile's middle, fully inside the tile — it must NOT touch any edge.
- The beak protrudes from the skull's left side: 26 units long, tapering to a single
  sharp tip that hooks slightly DOWN. The tip is the only sharp point.
- The junction between beak and skull is smooth — no step, no notch, no seam.
- ONE navy dot inside the skull = the eye. Diameter 9 units, placed upper-left of the
  skull's centre, 12 units from where the beak meets the skull. Plain circle only.
- One teal #2DD4A7 hairline, 1.2 units, along the beak's upper ridge only, stopping
  before the tip.

WHY: at 32px the mark must still read as a closed blob with one protrusion and one dot.
Any shape that runs off the tile edge reads as a band, not a bird.

NOT: no feathers, no brow, no crest, no second eye, no eyelid, no eyeball highlight,
no text, no gradient, no shadow, no outline stroke, no card details inside the skull.

OUTPUT: 2x2 grid, four variants differing in skull roundness, beak length (22 / 30 units),
eye diameter (8 / 11 units), and hook depth. If two quadrants look alike, redraw.
```

### 本轮验收

- [ ] 32px：能读出「闭合的头 + 左侧突出 + 一只眼」
- [ ] 16px：白形不碎成噪点，与相邻图标可区分
- [ ] 眼睛在 32px 仍可见（若不可见，说明头太小）
- [ ] 头不触任何边缘（触边即读成带子）
