# 古诗背诵视频生成器（poem-video-generator）

> A config-driven tool that turns a classical Chinese poem into a kid-friendly
> memorization video: picture-book scene illustrations, code-animated effects
> (falling leaves, a flying goose, rising sky lanterns, drifting clouds,
> sparkles), a small caption pill with the line and a plain-language
> explanation, narration, optional scene sound effects, code-synthesized
> pentatonic background music, and a final "look at the pictures and recite"
> review screen with keywords highlighted one by one. Swap the poem by
> editing one JSON file — no code changes.

把一首古诗做成方便孩子背诵的动画视频：每句一个简洁绘本风场景，
代码逐帧动画把诗句演出来（落叶飘、孤雁飞过、孔明灯升起、云飘、星光），
底部小字幕条放诗句 + 一句大白话，配朗读和跟画面对上的场景音效，
结尾四图并排「看图试着背」，关键词逐个高亮并带轻提示音。

为家里孩子背古诗而做：画面一眼能懂、意思有画面感、结尾能自己试着背。

![《九月九日忆山东兄弟》示例：四句诗对应四个绘本场景](docs/preview.jpg)

## 效果结构

1. **片头**：诗名 + 作者，背景场景缓推，落叶飘。
2. **逐句场景**：每句一张场景图，镜头推/移 + 与诗意对上的动效；
   底部字幕条显示诗句和大白话解释；朗读 + 场景音效（如风声、雁叫、
   节日人声、登山脚步）垫在下面。
3. **看图背诵**：所有场景缩略图并排（每行最多 4 个，多了自动换行），
   每句的关键词依次高亮，孩子看着图自己背。
4. **配乐**（可选）：代码合成的五声音阶拨弦轻音乐
   （Karplus-Strong 拨弦 + 柔和铺底），不依赖任何音频素材。

场景数量不限于 4 句，绝句、律诗、词都可以，改配置即可。

## 快速开始

需要 Python 3.10+，以及系统安装 [ffmpeg](https://ffmpeg.org/download.html)
（含 ffprobe，并加入 PATH）。

```bash
pip install -r requirements.txt
python -m poem_video build examples/jiuyuejiuri/config.json
```

生成的视频在 `examples/jiuyuejiuri/jiuyuejiuri.mp4`（约 59 秒，1280×720）。
也可以用 `-o` 指定输出路径：

```bash
python -m poem_video build examples/jiuyuejiuri/config.json -o out.mp4
```

示例自带《九月九日忆山东兄弟》的 4 张场景图和朗读音频，开箱可跑。
场景音效文件不在仓库里（见下文「音效说明」），缺失时自动跳过，
不影响构建。

字体：自动查找系统的 Noto CJK 字体；没有的话建议安装
[Noto Serif/Sans CJK](https://fonts.google.com/noto)，
或在配置 `fonts` 里指定字体文件路径。

## 做一首自己的诗

复制 `examples/jiuyuejiuri/` 整个目录，替换素材、改 `config.json`：

- **场景图**：每句一张，16:9 横图，简洁绘本风、每句一个一眼能懂的大主体
  效果最好（可以用 AI 生图工具生成）。
- **朗读**：每句一个 mp3（诗句 + 大白话一起读），片头和结尾各一个；
  自己录或用任意 TTS 生成都可以。
- **配置**：诗句、大白话、关键词、动效、镜头、音效槽位都在 JSON 里。

### 配置格式

```jsonc
{
  "output": "out.mp4",                    // 输出文件名（相对配置目录）
  "video": {"width": 1280, "height": 720, "fps": 24, "crossfade": 0.6},
  "fonts": {"serif": null, "sans": null, "sans_bold": null},  // null=自动查找
  "music": {"enabled": true, "volume": 0.32, "bpm": 72},      // 代码合成配乐开关
  "title": {                              // 片头，可省略
    "text": "《静夜思》", "subtitle": "唐 · 李白",
    "image": "images/scene1.jpg", "duration": 6.5,
    "audio": "audio/title.mp3",
    "camera": {"from": [0.5, 0.5, 1.0], "to": [0.5, 0.45, 0.85]},
    "effects": [{"type": "ginkgo_leaves", "count": 30}],
    "sfx": []
  },
  "scenes": [                             // 每句一个场景，数量不限
    {
      "text": "床前明月光",                 // 诗句
      "explanation": "月光洒在我的床前",     // 大白话解释
      "keyword": "明月",                    // 结尾看图背诵的高亮词
      "image": "images/scene1.jpg",
      "duration": 10.0,                   // 省略则按朗读时长自动定
      "audio": "audio/line1.mp3",
      "camera": {"from": [0.45, 0.5, 0.96], "to": [0.55, 0.46, 0.84]},
      "effects": ["sparkles", {"type": "maple_leaves", "count": 20}],
      "sfx": [{"file": "sfx/night.mp3", "start": 0, "delay": 0,
               "duration": 10.0, "volume": 0.12}]
    }
  ],
  "review": {                             // 结尾看图背诵，可省略
    "text": "看图试着背出四句",
    "lead_in": 2.0, "per_item": 3.0,      // 每个关键词高亮的间隔
    "audio": "audio/review.mp3",
    "chime": true, "ticks": true          // 提示音开关
  }
}
```

- `camera.from/to`：`[中心x, 中心y, 裁剪宽占底图比例]`，均为 0~1。
  比例从大到小是推近，中心移动是平移/升降。
- 所有相对路径都相对于 `config.json` 所在目录。

### 可用动效（effects）

| 动效 | 效果 | 适合 |
|---|---|---|
| `ginkgo_leaves` | 银杏叶飘落 | 秋天、思乡 |
| `maple_leaves` | 红叶飘落 | 秋天、登高 |
| `petals` | 花瓣飘落 | 春天、节日 |
| `light_dots` | 暖色光点浮动 | 灯火、夜晚、节日 |
| `clouds` | 云朵飘移 | 山水、天空 |
| `sparkles` | 星光闪烁 | 夜晚、山顶 |
| `goose` | 孤雁扇翅飞过天空 | 异乡、秋天 |
| `sky_lanterns` | 孔明灯缓缓升起 | 节日、许愿 |

写成字符串用默认数量，或 `{"type": "...", "count": 30}` 自定义数量；
一个场景可以叠加多个动效。

## 音效说明

场景音效（风声、雁叫、节日人声、脚步声、鸟鸣等真录音）**不包含在仓库里**：
这类素材多来自免费音效库，授权各异，不能随仓库再分发。

自己补的方法：去 [freesound.org](https://freesound.org) 按场景搜真录音
（英文关键词，如 `autumn wind leaves`、`geese overhead`、
`festival crowd ambience`、`footsteps gravel`、`birds singing`），
下载后按配置里 `sfx` 的 `file` 路径放进示例的 `sfx/` 目录即可，
不用改配置。`start` 是从音效文件的第几秒截取，`volume` 建议 0.06~0.3，
垫在朗读下面。文件缺失时自动跳过，不报错。

配乐是代码合成的（`poem_video/music.py`），无版权问题，可自由使用。

## 项目结构

```
poem_video/
  engine.py    # 渲染引擎：镜头、动效、字幕条、看图背诵、混音
  music.py     # 代码合成五声音阶配乐
  cli.py       # 命令行入口
examples/
  jiuyuejiuri/ # 《九月九日忆山东兄弟》完整示例（场景图+朗读+配置）
```

## 许可证

代码以 [MIT](LICENSE) 许可证发布。示例中的场景图与朗读音频随仓库一并提供，
可随本项目使用；自行替换素材时请确认素材的授权。
