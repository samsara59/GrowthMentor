"""Build two source trees without copying private settings or credentials."""

import argparse
import json
from pathlib import Path
import re
import shutil

SOURCE = Path(__file__).resolve().parents[1] / "app" / "clients" / "mini"


def build(origin, output):
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", origin):
        raise ValueError("请指定工作台 HTTPS 域名，不含路径、密钥或查询参数。")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    for platform, markup, style in (("wechat", "wxml", "wxss"), ("feishu", "ttml", "ttss")):
        target = output / platform
        target.mkdir()
        for name in ("capture.js", "protocol.js", "app.js", "app.json", "package.json"):
            shutil.copyfile(SOURCE / name, target / name)
        shutil.copyfile(SOURCE / "capture.view", target / ("capture." + markup))
        shutil.copyfile(SOURCE / "capture.style", target / ("capture." + style))
        (target / "endpoint.js").write_text(
            "module.exports = " + json.dumps(origin + "/api/v1/clients/sync") + ";\n",
            encoding="utf8",
        )
        (target / "project.config.json").write_text(
            json.dumps(
                {"projectname": "growthmentor", "appid": "", "setting": {"es6": True}}, indent=2
            ),
            encoding="utf8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origin")
    parser.add_argument("output")
    args = parser.parse_args()
    build(args.origin, args.output)
