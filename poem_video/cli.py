"""命令行入口：python -m poem_video build <config.json> [-o 输出.mp4]"""
import argparse
import sys

from .engine import build


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="poem_video", description="把古诗做成儿童背诵动画视频")
    sub = parser.add_subparsers(dest="command", required=True)
    p_build = sub.add_parser("build", help="按 JSON 配置构建视频")
    p_build.add_argument("config", help="配置文件路径，如 examples/jiuyuejiuri/config.json")
    p_build.add_argument("-o", "--output", help="输出 mp4 路径（默认用配置里的 output）")
    args = parser.parse_args(argv)
    if args.command == "build":
        try:
            build(args.config, args.output)
        except (FileNotFoundError, ValueError, RuntimeError) as e:
            print(f"构建失败: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
