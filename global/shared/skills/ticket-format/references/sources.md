# ticket-format 的外部出處

開啟日期：2026-12-09，皆以 WebFetch 實際開啟。引文為原文短引。「自訂」指具體做法是本 skill 訂的，外部來源只提供方向。

## 規則 → 出處

| 規則 | 出處 | 備註 |
|---|---|---|
| §1 標題寫問題不寫修法、讓人一眼看懂 | S1、S2、S3 | 代號換成白話、40 字參考上限為自訂；S1 的上限是英文 60 字元或約 10 個英文字 |
| §2 prefix 的值與 label 清單由專案定 | S4、S5 | 「同清單混放多團隊才加 prefix」為自訂 |
| §3 段落順序：情況→重現步驟→要做什麼→驗收條件 | S1、S2、S6 | S1、S2 只談問題票；S6 只是功能需求「情境先於驗收條件」的旁證；功能票套同一順序是自訂 |
| §4 規則 5 括號補充拆成獨立句 | S7 | 「依據：」句與 80 字檢查點為自訂；80 字借 `writing-principles` 原則 6 的單句參考上限 |

## 來源

### S1. Bugzilla Bug Writing Guidelines
https://bugzilla.mozilla.org/page.cgi?id=bug-writing.html（MDN 舊網址 301 轉到這裡）
- 〈Writing a clear summary〉："A good summary should quickly and uniquely identify a bug report. It should explain the problem, not your suggested solution."
- 同節的好壞例："Cancelling a File Copy dialog crashes File Manager" 對 "Software crashes"。
- 〈General Outline of a bug Report〉的欄位順序：Summary、Component、Version、OS、Description、Steps to Reproduce、Actual Results、Expected Results。

### S2. GitHub Docs：Quickstart for GitHub Issues
https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/quickstart
- 〈Filling in information〉："Give your issue a descriptive title. The title should convey at a glance what the issue is about."
- 同節："if this is a bug report, describe the steps to reproduce the bug, the expected result, and the actual result."

### S3. ClickUp：How to Write a Good Bug Report
https://clickup.com/blog/how-to-write-a-bug-report/
- 〈Title or summary〉："It should be clear enough that anyone understands the nature of the bug at a glance."

### S4. GitLab Docs：Labels
https://docs.gitlab.com/development/labels/
- 〈Labels〉："All labels, their meaning and priority are defined on the labels page."
- 〈Type labels〉："Every issue should have one and only one."

### S5. W3C：Labels and Other Metadata for Issues and Pull Requests
https://www.w3.org/guide/github/issue-metadata
- 導言："This page describes how to use GitHub labels, milestones, and projects in a uniform way across W3C specifications."

### S6. Atlassian：User stories
https://www.atlassian.com/agile/project-management/user-stories
- 〈What is in a user story?〉："The standard format is: 'As a [user], I want [goal] so that [reason].'" 故事句本身先講誰、要什麼、為什麼；頁面沒有明說段落先後，這裡只當「情境先於驗收條件」的旁證。

### S7. WordPress Documentation Style Guide：Parentheses
https://make.wordpress.org/docs/style-guide/punctuation/parentheses/
- "Avoid using parentheses in standard sentences unless absolutely needed."
- "Readers tend to overlook content inside parentheses, so avoid enclosing important information in them."
