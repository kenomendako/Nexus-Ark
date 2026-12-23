export function itemChosenImage(draft) {
  return draft.imageSource === "generated" ? draft.imagePath : draft.photoPath;
}

export function generatedProfileText(profile) {
  const labels = {
    flavor_text: "紹介文", description: "説明", appearance: "外観", color: "色", design: "形・デザイン",
    taste_profile: "味覚", sweetness: "甘味", saltiness: "塩味", sourness: "酸味", bitterness: "苦味", umami: "旨味",
    time_profile: "味の変化", time: "味の変化", top: "第一印象", middle: "中盤", last: "後味",
    onset: "口に入れた時", development: "味わっている時", finish: "余韻", design_detail: "デザイン",
    physical_sensation: "身体感覚", physical: "物理的な特徴", temperature: "温度", texture: "質感",
    astringency: "渋み", viscosity: "とろみ", weight: "重み", synesthesia: "イメージ", emotion: "感情", landscape: "情景",
  };
  const lines = (data, depth = 0) => Object.entries(data || {}).flatMap(([key, value]) => {
    if (["name", "category", "kind", "base_description", "id", "creator", "amount", "image_path", "is_new"].includes(key) || value == null) return [];
    if (key === "physical" && data.physical_sensation) return [];
    const prefix = "  ".repeat(depth);
    const label = labels[key] || (key.endsWith("_desc") && labels[key.slice(0, -5)]
      ? `${labels[key.slice(0, -5)]}の特徴` : key);
    return typeof value === "object" && !Array.isArray(value)
      ? [`${prefix}${label}`, ...lines(value, depth + 1)]
      : [`${prefix}${label}: ${Array.isArray(value) ? value.join("、") : String(value)}`];
  });
  return lines(profile).join("\n");
}
