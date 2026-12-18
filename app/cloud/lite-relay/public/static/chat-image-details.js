// 履歴に保存される画像説明の2形式だけを抽出する。元のHTMLは描画に使わない。
const IMAGE_DETAILS = /^[ \t]*<details(?:[ \t]+open(?:=(?:"open"|'open'|open|""))?)?[ \t]*>[ \t\r\n]*<summary>[ \t]*(?:📸[ \t]*)?(画像キャプション|(?:🖼️?[ \t]*)?画像詳細)[ \t]*<\/summary>[ \t]*(?:\r?\n)?([\s\S]*?)<\/details>[ \t]*(?=\r?$)/gmu;

export function splitChatImageDetails(text) {
  const source = String(text || "");
  const details = [];
  const body = source.replace(IMAGE_DETAILS, (_, heading, content) => {
    const label = heading.endsWith("画像詳細") ? "画像詳細" : "画像キャプション";
    const description = content.trim();
    const failed = label === "画像キャプション" && /^（(?:画像)?(?:の)?キャプション(?:生成エラー|を生成できませんでした)/u.test(description);
    details.push({ label, description: failed ? "キャプションを取得できませんでした。" : description });
    return "";
  });
  return { body: details.length ? body.replace(/\n{3,}/g, "\n\n").trim() : source, details };
}
