const form = document.querySelector("#ask");
const question = document.querySelector("#question");
const send = document.querySelector("#send");
const status = document.querySelector("#status");
const answer = document.querySelector("#answer");
const fixture = document.querySelector("#fixture");
const live = document.querySelector("#live");
const model = document.querySelector("#model");
const selectedModel = document.querySelector("#selected-model");
model.addEventListener("change", () => {
  selectedModel.textContent = "目前選用 " + model.value;
  if (!answer.hidden) status.textContent = "下次送出將使用 " + model.value + "。";
});

for (const button of document.querySelectorAll(".examples button")) {
  button.addEventListener("click", () => {
    question.value = button.textContent.trim();
    question.focus();
  });
}
function setMode(mode) {
  fixture.hidden = mode !== "fixture";
  live.hidden = mode !== "live";
}
fetch("/api/status").then(r => r.json()).then(({mode}) => {
  setMode(mode);
}).catch(() => { status.textContent = "無法連線至本機服務。"; });

function show(tag, text, parent = answer) {
  const item = document.createElement(tag);
  item.textContent = text;
  parent.append(item);
  return item;
}

const referenceStatus = {
  verified: "章節已核對",
  invalid: "章節無效（依本系統章節編號）",
  missing: "尚待查核（本版本缺節）",
  unavailable: "尚待查核（經文索引無法使用）",
  unresolved: "尚待查核（引註格式未能解析）",
};
const quoteStatus = {
  exact: "引文相符",
  partial: "部分引文相符",
  paraphrase: "標示為意譯",
  mismatch: "引文與本版本不一致",
  inconclusive: "引文尚待查核",
};

function describeIssue(issue) {
  if (!issue) return "";
  if (issue.kind === "invalid_book") return "此書卷名稱不在 CAIF 章節索引中";
  if (issue.kind === "invalid_chapter") {
    return `${issue.book}沒有第 ${issue.chapter} 章。章數範圍為 1–${issue.chapter_max}。`;
  }
  if (issue.kind === "invalid_verse") {
    return `${issue.book}第 ${issue.chapter} 章沒有第 ${issue.verse} 節。該章節數範圍為 1–${issue.verse_max}，全書共 ${issue.chapter_max} 章。`;
  }
  if (issue.kind === "reversed_range") return "範圍的終點不得早於起點";
  return "";
}

function showVerses(details, verses, edition) {
  for (const verse of verses) {
    show("p", verse.chapter + ":" + verse.verse + "　" + (verse.text ?? "本版本未收錄"), details);
  }
  if (edition) show("p", edition.attribution + "｜" + edition.translation_id, details);
}

function showScripture(passages, title) {
  if (!passages.length) return;
  const area = document.createElement("section");
  answer.append(area);
  show("h3", title, area);
  for (const passage of passages) {
    const labels = [passage.reference, referenceStatus[passage.status],
      ...(passage.quotation_statuses ?? []).map(status => quoteStatus[status])].filter(Boolean);
    const issue = describeIssue(passage.issue);
    show("p", labels.join("｜"), area);
    if (issue) show("p", issue, area);
    if (passage.verses.length) {
      const details = document.createElement("details");
      area.append(details);
      show("summary", "查看經文", details);
      showVerses(details, passage.verses, passage.edition);
    }
    if (passage.context) {
      const details = document.createElement("details");
      area.append(details);
      show("summary", "查看上下文", details);
      if (passage.context.status !== "verified") {
        show("p", referenceStatus[passage.context.status], details);
      }
      showVerses(details, passage.context.verses, passage.context.edition);
    }
  }
}
form.addEventListener("submit", async event => {
  event.preventDefault();
  send.disabled = true;
  model.disabled = true;
  answer.hidden = true;
  answer.replaceChildren();
  status.textContent = "正在準備回答，請稍候。";
  try {
    const response = await fetch("/api/answer", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question: question.value, model: model.value}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    setMode(result.mode);
    show("h2", result.mode === "fixture" ? "介面測試示例（" + result.model + "）" : result.model + "｜本機模型回答");
    for (const {heading, text} of result.sections) {
      show("h3", heading);
      if (text) show("p", text);
    }
    if (result.question_scripture.length || result.scripture.length) {
      show("p", "章節與上下文查核僅比對所列版本。經文的理解與應用仍需分辨。");
    }
    showScripture(result.question_scripture, "問題中的經文");
    showScripture(result.scripture, "回答中的經文");
    if (result.output_limit_reached) show("p", "回答已達長度上限，結尾可能不完整。");
    answer.hidden = false;
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message || "本機服務暫時無法回答。";
  } finally {
    send.disabled = false;
    model.disabled = false;
  }
});
