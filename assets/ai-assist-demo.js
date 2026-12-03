const codeWindow = document.getElementById("code-window");
const assistMessage = document.getElementById("assist-message");

const sampleCode = `#include <bits/stdc++.h>
using namespace std;

int main() {
  ios::sync_with_stdio(false);
  cin.tie(nullptr);

  int n;
  cin >> n;
  vector<int> a(n);
  for (int i = 0; i < n; ++i) cin >> a[i];

  long long ans = 0;
  for (int x : a) ans += x;
  cout << ans << "\\n";
}`;

const messages = [
  "AI補助: まずは問題をよく読み、自分の言葉で整理してみよう。",
  "AI補助: いきなり完成形を目指さず、部分問題ごとに実装すると進めやすい。",
  "AI補助: 提出前に計算量と境界ケースの確認を忘れずに。"
];

let i = 0;
let msgIndex = 0;

function typeCode() {
  if (i <= sampleCode.length) {
    codeWindow.textContent = sampleCode.slice(0, i);
    i += 1;
    setTimeout(typeCode, 20);
    return;
  }

  setTimeout(() => {
    i = 0;
    msgIndex = (msgIndex + 1) % messages.length;
    codeWindow.textContent = "";
    typeCode();
  }, 1400);
}

function rotateMessage() {
  assistMessage.textContent = messages[msgIndex];
  setTimeout(rotateMessage, 2200);
}

typeCode();
rotateMessage();
