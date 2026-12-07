const codeWindow = document.getElementById("code-window");
const assistButton = document.getElementById("assist-button");
const assistStatus = document.getElementById("assist-status");

const originalCode = `int main() {
  return 0;
}`;

const asciiChokudai = atob(
  "ICAgICAgICAgICAgICAgICAgICAgICAgLwogICAgICAgICAgICAgICAgICAgICAgIC8gKC8vLi9cXFwpCiAgICAgICAgICAgICAgICAgICgvLy8vLy8vLy9cXFxcXFxcKQogICAgICAgICAgICAgICAgKC8vLy8vLy8vLy8vLy9cXFxcXFxcKQogICAgICAgICAgICAgICgvLy8vLy8vLy8vLy8vLyAgIFxcXFxcXCkKICAgICAgICAgICAgKC8vLy8vLy8vLy8vLy8vICAgICAgIFxcXFxcXCkKICAgICAgICAgICAoLy8vLy8vLy8vLy8vLyAgICAgICAgICAgXFxcXFwpCiAgICAgICAgICAgKC8vLy8vLy8vLy8vIC8gICAgICAgX18gIFxcXFxcXCkKICAgICAgICAgICgvLy8vLy8vLy8vLS0gICAgICBgKiogKmAgIFxcXFxcKQogICAgICAgICAgKC8vLy8vLy8gX19fXyAgICAgICAtLS0tPiAgXFxcXFwpCiAgICAgICAgICAoLy8vLy8vICAgIH4gICAgICAgICcnICAgICAgXFxcKQogICAgICAgICAgICgvLy8gICAgICAgIC8gICAgIFwgICAgICAgIFxcKQogICAgICAgICAgICAgXFwgICAgIC8gICBgLS0tJyAgICBcICAgICAvCiAgICAgICAgICAgICAgICggICAgXCA8PS0tLS0tLT1eKi8gICAgKQogICAgICAgICAgICAgICAgICggICAgIGBgJycnJydgICAgICAgKQogICAgICAgICAgICAgICAgICB8XCAgICAgICAgICAgICAgICAvfAogICAgICAgICAgICAgICAgICB8ICBgXCAgICAgICAgICAvJyAgfAogICAgICAgICAgICAgICAgICB8ICAgICBgYC0tLS0tJycgICAgIFwKICAgICAgICAgICAgICAgIC8jLyAgICAgICAgICAgICAgICAgICAgXCMjYFwKICAgICAgICAgICAgLyMjIyMvXCAgICAgICAgICAgICAgICAgICAvIFwjIyMjYFwKICAgICAgIC8jIyMjIyMjIy8gIFwgICAgICAgICAgICAgICAgLycgICBcIyMjIyMjIyNgXA=="
);
const lineChokudai = asciiChokudai.split("\n");
const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

function setEditor(value) {
  codeWindow.textContent = value;
}

function speakingChokudai(message) {
  const lines = [...lineChokudai];
  lines[7] += `      <  ${message}`;
  return lines;
}

async function runAnimation() {
  assistButton.disabled = true;
  assistStatus.textContent = "智神を召喚しています…";

  let source = "";
  setEditor(`\n${source}`);
  await sleep(1000);
  setEditor(`智\n${source}`);
  await sleep(500);
  setEditor(`智　神\n${source}`);
  await sleep(500);
  setEditor(`智　神　降\n${source}`);
  await sleep(500);
  setEditor(`智　神　降　臨\n${source}`);
  await sleep(500);

  const appearance = ["智　神　降　臨", "", "", ...lineChokudai];
  for (let i = 1; i <= appearance.length; i += 1) {
    await sleep(100);
    setEditor(`${appearance.slice(0, i).join("\n")}\n${source}`);
  }

  await sleep(1000);
  setEditor(`#include <bits/stdc++.h>\n\n\n${asciiChokudai}\n${source}`);
  await sleep(500);
  setEditor(`#include <bits/stdc++.h>\nusing namespace std;\n\n${asciiChokudai}\n${source}`);
  await sleep(500);
  setEditor(`#include <bits/stdc++.h>\nusing namespace std;\n#include <atcoder/all>\n${asciiChokudai}\n${source}`);
  await sleep(500);
  source = "int main() {";
  setEditor(`#include <bits/stdc++.h>\nusing namespace std;\n#include <atcoder/all>\n${source}\n${asciiChokudai}`);
  await sleep(500);
  source = "int main() {\n  return 0;";
  setEditor(`#include <bits/stdc++.h>\nusing namespace std;\n#include <atcoder/all>\n${source}\n${asciiChokudai}`);
  await sleep(500);
  source = originalCode;
  setEditor(`#include <bits/stdc++.h>\nusing namespace std;\n#include <atcoder/all>\n${source}\n${asciiChokudai}`);
  await sleep(1000);

  const farewell = speakingChokudai("あとは頑張るのじゃぞ");
  for (let i = appearance.length - 1; i >= 0; i -= 1) {
    await sleep(100);
    setEditor(
      `#include <bits/stdc++.h>\nusing namespace std;\n#include <atcoder/all>\n${source}\n${farewell
        .slice(0, i)
        .join("\n")}`
    );
  }

  setEditor(`#include <bits/stdc++.h>\nusing namespace std;\n#include <atcoder/all>\n${source}`);
  assistStatus.textContent = "完了しました。もう一度見る場合は「AI補助」を押してください。";
  assistButton.disabled = false;
}

setEditor("");
window.addEventListener("load", runAnimation, { once: true });
assistButton.addEventListener("click", runAnimation);
