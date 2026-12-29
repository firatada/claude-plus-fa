// The verification e-mail (HTML and plain text) and the page its button opens. English and Turkish.
// A link in the e-mail is always a button; only the plain-text part spells the address out. Nothing about marketing.

export const languageOf = (locale) => (/^tr\b/i.test(locale || "") ? "tr" : "en");
// Accept-Language: the first of en and tr the browser lists, else English.
export const languageAccepted = (header) => {
  for (const part of String(header || "").split(",")) {
    const m = /^\s*(tr|en)\b/i.exec(part);
    if (m) return m[1].toLowerCase();
  }
  return "en";
};

export const MAIL = {
  en: {
    subject: "Verify your e-mail for Field Agents",
    heading: "Verify your e-mail",
    lines: ["Thanks for signing up for Field Agents.", "Press the button below to start using it."],
    button: "Verify my e-mail",
    small: (h) => `The link works for ${h} hours. If you did not sign up, ignore this e-mail.`,
  },
  tr: {
    subject: "Field Agents için e-postanızı doğrulayın",
    heading: "E-postanızı doğrulayın",
    lines: ["Field Agents'a kaydolduğunuz için teşekkürler.", "Kullanmaya başlamak için aşağıdaki düğmeye basın."],
    button: "E-postamı doğrula",
    small: (h) => `Bağlantı ${h} saat geçerlidir. Kaydı siz yapmadıysanız bu e-postayı yok sayın.`,
  },
};

const FONT = "font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,Roboto,Helvetica,Arial,sans-serif";
const BLUE = "#1b4df5";

// Tables and inline styles for Outlook; the VML block is its button. Every surface carries its own background and
// text colour, and the dark rules swap both together, so no client can leave white text on white.
export function verificationMail({ lang, link, mascot, hours }) {
  const w = MAIL[lang] || MAIL.en;
  const html = `<!doctype html>
<html lang="${lang}" xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:w="urn:schemas-microsoft-com:office:word">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<title>${w.subject}</title>
<style>
@media (prefers-color-scheme: dark) {
  .bg { background-color:#12151c !important; }
  .card { background-color:#1d222d !important; border-color:#323949 !important; }
  .h, .p { color:#f1f3f8 !important; }
  .s { color:#a9b1c4 !important; }
}
[data-ogsc] .h, [data-ogsc] .p { color:#f1f3f8 !important; }
[data-ogsc] .s { color:#a9b1c4 !important; }
[data-ogsb] .bg { background-color:#12151c !important; }
[data-ogsb] .card { background-color:#1d222d !important; }
</style>
</head>
<body class="bg" style="margin:0;padding:0;background-color:#f2f4f9">
<table role="presentation" class="bg" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#f2f4f9" style="background-color:#f2f4f9">
<tr><td align="center" style="padding:32px 12px">
<!--[if mso]><table role="presentation" width="480" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->
<table role="presentation" class="card" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#ffffff" style="max-width:480px;background-color:#ffffff;border:1px solid #e3e7f0;border-radius:16px">
<tr><td align="center" style="padding:32px 24px 8px">
<img src="${mascot}" width="120" height="120" alt="Field Agents" style="display:block;width:120px;height:120px;border:0;${FONT};font-size:16px;color:${BLUE}">
</td></tr>
<tr><td align="center" style="padding:8px 24px 0">
<h1 class="h" style="margin:0;${FONT};font-size:24px;line-height:32px;font-weight:700;color:#0a1a40">${w.heading}</h1>
</td></tr>
<tr><td align="center" style="padding:12px 24px 0">
<p class="p" style="margin:0;${FONT};font-size:16px;line-height:24px;color:#0a1a40;text-wrap:balance">${w.lines.join("<br>")}</p>
</td></tr>
<tr><td align="center" style="padding:24px 24px 0">
<!--[if mso]><v:roundrect href="${link}" style="height:52px;v-text-anchor:middle;width:280px" arcsize="20%" stroke="f" fillcolor="${BLUE}"><w:anchorlock/><center style="color:#ffffff;font-family:'Segoe UI',Arial,sans-serif;font-size:17px;font-weight:bold">${w.button}</center></v:roundrect><![endif]-->
<!--[if !mso]><!-->
<a href="${link}" target="_blank" style="display:inline-block;min-width:220px;padding:16px 30px;background-color:${BLUE};border-radius:10px;${FONT};font-size:17px;line-height:20px;font-weight:700;color:#ffffff;text-align:center;text-decoration:none">${w.button}</a>
<!--<![endif]-->
</td></tr>
<tr><td align="center" style="padding:24px 24px 0">
<p class="s" style="margin:0;${FONT};font-size:13px;line-height:19px;color:#6b7386;text-wrap:balance">${w.small(hours)}</p>
</td></tr>
<tr><td align="center" style="padding:16px 24px 28px">
<p class="s" style="margin:0;${FONT};font-size:13px;line-height:19px;font-weight:600;color:#6b7386">Field Agents</p>
</td></tr>
</table>
<!--[if mso]></td></tr></table><![endif]-->
</td></tr>
</table>
</body>
</html>`;
  const text = `${w.heading}\n\n${w.lines.join(" ")}\n\n${w.button}:\n${link}\n\n${w.small(hours)}\n\nField Agents\n`;
  return { subject: w.subject, html, text };
}

export const PAGES = {
  en: {
    ok: ["Your e-mail is verified", "You can go back to Field Agents."],
    gone: ["This link no longer works", "Go back to Field Agents and press Resend E-mail."],
  },
  tr: {
    ok: ["E-postanız doğrulandı", "Field Agents'a dönebilirsiniz."],
    gone: ["Bu bağlantı artık çalışmıyor", "Field Agents'a dönüp “E-postayı Yeniden Gönder” düğmesine basın."],
  },
};

export function verifyPage(lang, kind) {
  const [heading, line] = (PAGES[lang] || PAGES.en)[kind];
  return `<!doctype html>
<html lang="${lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><title>Field Agents</title>
<style>
body { margin:0; min-height:100vh; display:grid; place-content:center; justify-items:center; padding:24px; box-sizing:border-box;
  ${FONT}; background:#f2f4f9; color:#0a1a40; text-align:center; }
img { width:120px; height:120px; }
h1 { font-size:22px; margin:16px 0 8px; text-wrap:balance; }
p { margin:0; font-size:16px; text-wrap:balance; }
@media (prefers-color-scheme: dark) { body { background:#12151c; color:#f1f3f8; } }
</style></head>
<body><img src="/mascot.png" alt="Field Agents"><h1>${heading}</h1><p>${line}</p></body></html>`;
}
