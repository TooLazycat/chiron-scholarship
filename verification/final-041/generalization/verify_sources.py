"""보관해 둔 공식 페이지와 첨부의 바이트를 고정된 공개 수집 기록과 대조한다."""

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent


def checked_file(folder, relative, expected):
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError(f"원본을 확인할 수 없습니다: {relative}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"원본 지문이 다릅니다: {relative}")
    return data


def one_element(doc, locator):
    nodes = doc.xpath(locator)
    if len(nodes) != 1:
        raise ValueError(f"원문의 위치가 한 곳으로 확인되지 않습니다: {locator}")
    return nodes[0]


def article_text(element):
    from lxml import etree, html

    markup = etree.tostring(element, encoding="unicode", method="html")
    markup = re.sub(
        r"</(?:div|li|tr|p|h[1-6]|dd|dt|ul|table)>|<br\b[^>]*>", "\n", markup, flags=re.I
    )
    text = html.fromstring(markup).text_content()
    return "\n".join(
        re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()
    )


def verify(folder):
    from lxml import html

    folder = folder.resolve()
    manifest_bytes = (HERE / "sources.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    recovery = json.loads((HERE / "attachment-recovery.json").read_bytes())
    if hashlib.sha256(manifest_bytes).hexdigest() != recovery["manifest_sha256"]:
        raise ValueError("첨부 재수집 기록이 다른 공고 판본을 가리킵니다.")
    captures = {(r["id"], r["index"]): r for r in recovery["additional_captures"]}
    if len(captures) != len(recovery["additional_captures"]):
        raise ValueError("같은 첨부의 재수집 기록이 중복됐습니다.")
    verified = {
        "상세 HTML": 0,
        "제목 및 게시일 원문 위치": 0,
        "판본과 HTTP 수집 기록": 0,
        "전체 본문": 0,
        "공개 발췌": 0,
        "첨부파일": 0,
        "본문 삽입 이미지": 0,
        "재요청으로 확보": 0,
    }
    for row in manifest["cases"]:
        raw = checked_file(folder, row["raw_html_file"], row["raw_html_sha256"])
        verified["상세 HTML"] += 1
        doc = html.fromstring(raw, parser=html.HTMLParser(encoding="UTF-8"))
        title = " ".join(one_element(doc, row["title_locator"]).text_content().split())
        published = " ".join(one_element(doc, row["publication_locator"]).text_content().split())
        day = re.search(r"(\d{4})[.-](\d{2})[.-](\d{2})", row["publication_text"])
        if (
            title != row["title"]
            or row["publication_text"] not in published
            or day is None
            or date(*(int(part) for part in day.groups())).isoformat() != row["published_at"]
        ):
            raise ValueError(f"제목 또는 게시일의 근거가 다릅니다: {row['id']}")
        verified["제목 및 게시일 원문 위치"] += 1
        revision = row["source_revision"]
        meta = {
            n.get("property"): n.get("content")
            for n in doc.xpath("//meta[@property and @content]")
            if n.get("property")
            in {"article:modified_time", "article:published_time", "og:updated_time"}
        }
        receipt = json.loads((folder / row["raw_html_file"]).with_name("record.json").read_bytes())
        if (
            revision["metadata_verbatim"] != meta
            or revision["http_last_modified"] != receipt["last_modified"]
            or revision["http_etag"] != receipt["etag"]
            or row["observed_at"] != receipt["observed_at"]
            or row["official_url"] != receipt["url"]
            or row["raw_html_sha256"] != receipt["sha256"]
            or not len(raw) == row["raw_html_bytes"] == receipt["size"]
        ):
            raise ValueError(f"수집 판본과 HTTP 응답 기록이 다릅니다: {row['id']}")
        verified["판본과 HTTP 수집 기록"] += 1
        full = checked_file(folder, row["full_body_file"], row["full_body_sha256"]).decode("utf-8")
        if full != article_text(one_element(doc, row["article_locator"])):
            raise ValueError(f"보관된 HTML 본문과 재생 텍스트가 다릅니다: {row['id']}")
        verified["전체 본문"] += 1
        first, last = row["excerpt_lines"]
        excerpt = "\n".join(full.splitlines()[first - 1 : last])
        if (
            excerpt != row["body"]
            or hashlib.sha256(excerpt.encode()).hexdigest() != row["body_sha256"]
        ):
            raise ValueError(f"출처 행과 공개 발췌가 다릅니다: {row['id']}")
        verified["공개 발췌"] += 1
        for item in row["attachments"]:
            if item["status"] == "unavailable":
                capture = captures.pop((row["id"], item["index"]), None)
                if not capture or capture["status"] != "captured" or capture["url"] != item["url"]:
                    raise ValueError(f"같은 원본의 재수집 기록이 없습니다: {item['name']}")
                verified["재요청으로 확보"] += 1
            elif item["status"] == "captured":
                capture = item
            else:
                raise ValueError(f"미정의 수집 상태: {item['status']}")
            checked_file(folder, capture["raw_file"], capture["sha256"])
            verified[item["role"]] += 1
    if captures:
        raise ValueError("고정한 첨부 목록에 없는 재수집 기록이 있습니다.")
    return verified


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="공식 페이지 원본과 첨부를 보관한 폴더")
    print(json.dumps(verify(parser.parse_args().folder), ensure_ascii=False, indent=2))
