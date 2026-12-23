export function redactHtml(text, enabled, rules) {
  let result = escapeHtml(text || "");
  if (!enabled || !rules || rules.length === 0) {
    return result;
  }
  for (const rule of rules) {
    const findStr = rule.find;
    if (!findStr) continue;
    const replaceStr = rule.replace || "";
    const color = /^#[0-9a-f]{6}$/i.test(rule.color || "") ? rule.color : "";

    const escapedFind = escapeHtml(findStr);
    const escapedReplace = escapeHtml(replaceStr);

    const escapedRegex = escapedFind.replace(/[-\/\\^$*+?.()|[\]{}]/g, '\\$&');
    const regex = new RegExp(escapedRegex, 'g');

    if (color) {
      const replacementHtml = `<span style="background-color: ${color}; color: #ffffff; padding: 2px 4px; border-radius: 3px; font-weight: bold;">${escapedReplace}</span>`;
      result = result.replace(regex, () => replacementHtml);
    } else {
      result = result.replace(regex, () => escapedReplace);
    }
  }
  return result;
}

function escapeHtml(string) {
  if (typeof string !== 'string') {
    return string;
  }
  return string.replace(/[&<>"']/g, function (match) {
    const map = {
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#039;'
    };
    return map[match];
  });
}
