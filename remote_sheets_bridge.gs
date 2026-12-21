/**
 * Google Apps Script мост для Gemini с телефона -> J.A.R.V.I.S. Control (Air / Pro / Windows / Hetzner).
 *
 * Подключение (1 раз, 2 минуты):
 * 1. Создайте Google Таблицу «J.A.R.V.I.S. Очередь команд» со строкой заголовков:
 *    A: ID | B: Устройство (air/pro/office/hetzner) | C: Режим (shell/claude/gemini/status) | D: Команда | E: Статус | F: Ответ
 * 2. Откройте Расширения -> Apps Script, вставьте этот код.
 * 3. Вставьте домен туннеля (из start_tunnel.command, без протокола) и токен из .jarvis-control/remote_token.txt.
 * 4. Добавьте триггер по времени (каждую 1 минуту) на функцию processJarvisQueue.
 */

const JARVIS_TUNNEL_HOST = "YOUR-NODE.tailXXXX.ts.net";
const JARVIS_BEARER_TOKEN = "PASTE_TOKEN_FROM_REMOTE_TOKEN_TXT";

function processJarvisQueue() {
  const endpoint = ["https:", "", JARVIS_TUNNEL_HOST, "api", "remote", "tasks?wait=1"].join("/");
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();
  const rows = sheet.getDataRange().getValues();
  for (let i = 1; i < rows.length; i++) {
    const [id, device, mode, command, status] = rows[i];
    if (!command || (status && String(status).trim() !== "" && String(status).trim() !== "new")) {
      continue;
    }
    sheet.getRange(i + 1, 5).setValue("running");
    SpreadsheetApp.flush();
    try {
      const resp = UrlFetchApp.fetch(endpoint, {
        method: "post",
        contentType: "application/json",
        headers: { Authorization: "Bearer " + JARVIS_BEARER_TOKEN },
        payload: JSON.stringify({
          device: String(device || "air").trim(),
          mode: String(mode || "shell").trim(),
          command: String(command).trim(),
          source: "Gemini-Mobile"
        }),
        muteHttpExceptions: true
      });
      const data = JSON.parse(resp.getContentText() || "{}");
      sheet.getRange(i + 1, 1).setValue(data.id || id || "");
      sheet.getRange(i + 1, 5).setValue(data.status || ("HTTP " + resp.getResponseCode()));
      const out = data.output || data.danger_reason || data.error || resp.getContentText();
      sheet.getRange(i + 1, 6).setValue(String(out).slice(0, 45000));
    } catch (err) {
      sheet.getRange(i + 1, 5).setValue("error");
      sheet.getRange(i + 1, 6).setValue(String(err));
    }
  }
}
