"""별도 웹 서버 없이 실행하는 Windows용 생성 화면."""
import os
from pathlib import Path
import queue
import re
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from datetime import datetime

from .backend import ROOT
from .catalog import CATALOG, STYLES
from .schema import Request


class App:
    def __init__(self, root):
        self.root = root
        self.writer = None
        self.bundle = None
        self.saved = None
        self.events = queue.Queue()
        root.title("사건 공방 · 한국어 추리 시나리오 모델")
        root.geometry("1060x780")
        root.minsize(820, 620)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TLabel", font=("맑은 고딕", 10))
        style.configure("TButton", font=("맑은 고딕", 10), padding=8)
        frame = ttk.Frame(root, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="사건 공방", font=("맑은 고딕", 23, "bold")).pack(anchor="w")
        ttk.Label(frame, text="가상의 사건을 만들고, 단서를 연결해 정답을 찾아보세요.").pack(anchor="w", pady=(5, 16))
        fields = ttk.Frame(frame)
        fields.pack(fill="x")
        self.values = {}
        definitions = [("category", "사건 유형", list(CATALOG), "도난"),
                       ("suspects", "용의자 수", [3, 4, 5], "4"),
                       ("difficulty", "진행 난이도", ["쉬움", "보통", "어려움"], "보통"),
                       ("style", "문체", STYLES, STYLES[0])]
        for col, (key, label, options, default) in enumerate(definitions):
            ttk.Label(fields, text=label).grid(row=0, column=col, sticky="w", padx=(0, 12))
            var = tk.StringVar(value=default)
            self.values[key] = var
            ttk.Combobox(fields, textvariable=var, values=options, state="readonly", width=23 if key == "style" else 13).grid(row=1, column=col, sticky="ew", padx=(0, 12), pady=(5, 12))
            fields.columnconfigure(col, weight=1)
        for col, (key, label, default) in enumerate([("location", "가상 장소", "해온 기록관"), ("seed", "사건 번호 · 다른 숫자로 바꾸면 구성이 달라집니다", "42")]):
            ttk.Label(fields, text=label).grid(row=2, column=col * 2, columnspan=2, sticky="w")
            var = tk.StringVar(value=default)
            self.values[key] = var
            ttk.Entry(fields, textvariable=var).grid(row=3, column=col * 2, columnspan=2, sticky="ew", padx=(0, 12), pady=(5, 12))
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=(0, 12))
        self.generate_button = ttk.Button(bar, text="새 사건 생성", command=self.start)
        self.generate_button.pack(side="left")
        self.answer_button = ttk.Button(bar, text="진행자 정답 보기", state="disabled", command=self.show_answer)
        self.answer_button.pack(side="left", padx=8)
        self.folder_button = ttk.Button(bar, text="저장 폴더 열기", state="disabled", command=self.open_folder)
        self.folder_button.pack(side="left")
        self.status = tk.StringVar(value="준비됨 · 최초 생성 시 로컬 모델을 불러옵니다.")
        ttk.Label(frame, textvariable=self.status).pack(anchor="w", pady=(0, 10))
        self.text = scrolledtext.ScrolledText(frame, font=("맑은 고딕", 11), wrap="word", padx=16, pady=14, relief="flat")
        self.text.pack(fill="both", expand=True)
        self.show_text("도난 · 실종 · 사기 · 협박편지 · 훼손 · 살인\n\n유형과 장소를 선택한 뒤 ‘새 사건 생성’을 누르세요.\n\n생성 결과에는 용의자, 진술, 시간표, 단서 카드가 포함됩니다.\n정답과 해설은 진행자용 파일에 따로 저장합니다.\n\n쉬움은 시작 힌트 제공, 어려움은 단서 열람 단계가 추가됩니다.")
        root.after(100, self.poll)

    def show_text(self, value):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", re.sub(r"(?m)^#{1,3} ", "", value))
        self.text.configure(state="disabled")

    def start(self):
        try:
            req = Request(**{k: v.get() for k, v in self.values.items()})
        except Exception as exc:
            messagebox.showerror("입력 확인", str(exc))
            return
        self.generate_button.configure(state="disabled")
        self.answer_button.configure(state="disabled")
        self.folder_button.configure(state="disabled")
        self.status.set("사건 작성 중… 첫 실행은 모델 로딩 시간이 추가됩니다.")
        threading.Thread(target=self.work, args=(req,), daemon=True).start()

    def work(self, req):
        try:
            from .backend import LocalWriter
            from .engine import generate, save_bundle
            if self.writer is None:
                self.writer = LocalWriter()
            bundle = generate(req, self.writer)
            destination = ROOT / "output" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + req.category)
            save_bundle(bundle, destination)
            self.events.put(("success", bundle, destination))
        except Exception as exc:
            self.events.put(("error", str(exc), None))

    def poll(self):
        try:
            event, value, path = self.events.get_nowait()
        except queue.Empty:
            pass
        else:
            self.generate_button.configure(state="normal")
            if event == "success":
                from .engine import render_player
                self.bundle, self.saved = value, path
                self.show_text(render_player(value.player))
                self.status.set(f"완료 · {value.metadata['elapsed_seconds']}초 · 플레이어/진행자 파일 저장됨")
                self.answer_button.configure(state="normal")
                self.folder_button.configure(state="normal")
            else:
                self.status.set("생성 실패 · 오류를 확인한 뒤 다시 시도할 수 있습니다.")
                messagebox.showerror("생성 실패", value)
        self.root.after(100, self.poll)

    def show_answer(self):
        from .engine import render_solution
        window = tk.Toplevel(self.root)
        window.title("진행자 전용 · 정답과 해설")
        window.geometry("760x600")
        text = scrolledtext.ScrolledText(window, wrap="word", font=("맑은 고딕", 11), padx=20, pady=20)
        text.pack(fill="both", expand=True)
        text.insert("1.0", re.sub(r"(?m)^#{1,3} ", "", render_solution(self.bundle)))
        text.configure(state="disabled")

    def open_folder(self):
        os.startfile(str(self.saved))


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
