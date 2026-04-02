"""
====================================================================
  AUTOMACAO DE RENOMEACAO DE ARQUIVOS XML e PDF - DOCNUM EXTRACTOR
  Versao: 2.0
  Dependencias:
    pip install pdfplumber pymupdf pytesseract Pillow PyPDF2
  Tesseract OCR (instalador separado para Windows):
    https://github.com/UB-Mannheim/tesseract/wiki
    Marque "Additional language data (Portuguese)" na instalacao.

  NOVIDADE v2.0:
  - PDFs baseados em IMAGEM (escaneados) agora sao suportados via OCR
  - Tentativas em cascata: pdfplumber -> pymupdf -> PyPDF2 -> OCR
====================================================================
"""

import os
import re
import sys
import threading
import subprocess
import xml.etree.ElementTree as ET
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ── Deteccao de dependencias ──────────────────────────────────────
try:
    import pdfplumber
    PDFPLUMBER_OK = True
except ImportError:
    PDFPLUMBER_OK = False

try:
    import fitz  # pymupdf
    PYMUPDF_OK = True
except ImportError:
    PYMUPDF_OK = False

try:
    import PyPDF2
    PYPDF2_OK = True
except ImportError:
    PYPDF2_OK = False

try:
    import pytesseract
    from PIL import Image
    import io
    OCR_OK = True
    # Caminho padrao do Tesseract no Windows
    _tess_paths = [
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        r"C:\Users\%s\AppData\Local\Programs\Tesseract-OCR\tesseract.exe" % os.environ.get("USERNAME", ""),
    ]
    for _p in _tess_paths:
        if os.path.isfile(_p):
            pytesseract.pytesseract.tesseract_cmd = _p
            break
except ImportError:
    OCR_OK = False

PDF_DISPONIVEL = PDFPLUMBER_OK or PYMUPDF_OK or PYPDF2_OK or OCR_OK


# ====================================================================
#  LOGICA DE NEGOCIO
# ====================================================================

PADRAO_DOCNUM = re.compile(
    r"DOCNUM\s*[:\-]?\s*([\d](?:[\d\s]{0,30}[\d]))\s*-?\s*(?:SUB\b)?",
    re.IGNORECASE
)


def extrair_docnum(texto):
    match = PADRAO_DOCNUM.search(texto)
    if not match:
        return ""
    return re.sub(r"\s+", "", match.group(1))


def _extrair_texto_pdfplumber(caminho):
    """Melhor para PDFs com texto real."""
    if not PDFPLUMBER_OK:
        return ""
    try:
        partes = []
        with pdfplumber.open(caminho) as pdf:
            for pagina in pdf.pages:
                t = pagina.extract_text()
                if t:
                    partes.append(t)
        return " ".join(partes)
    except Exception:
        return ""


def _extrair_texto_pymupdf(caminho):
    """Segunda opcao para PDFs com texto real."""
    if not PYMUPDF_OK:
        return ""
    try:
        doc = fitz.open(caminho)
        partes = [pagina.get_text() for pagina in doc]
        doc.close()
        return " ".join(partes)
    except Exception:
        return ""


def _extrair_texto_pypdf2(caminho):
    """Terceira opcao."""
    if not PYPDF2_OK:
        return ""
    try:
        partes = []
        with open(caminho, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for pagina in reader.pages:
                try:
                    t = pagina.extract_text()
                    if t:
                        partes.append(t)
                except Exception:
                    pass
        return " ".join(partes)
    except Exception:
        return ""


def _extrair_texto_ocr(caminho, log_fn):
    """
    Ultima opcao: renderiza cada pagina como imagem e faz OCR.
    Requer pymupdf (para renderizar) + pytesseract + Pillow.
    """
    if not OCR_OK:
        log_fn("[AVISO] OCR nao disponivel. Instale: pip install pytesseract Pillow")
        log_fn("[AVISO] Tambem instale o Tesseract OCR: https://github.com/UB-Mannheim/tesseract/wiki")
        return ""
    if not PYMUPDF_OK:
        log_fn("[AVISO] pymupdf necessario para OCR. Instale: pip install pymupdf")
        return ""
    try:
        doc = fitz.open(caminho)
        partes = []
        for pagina in doc:
            # Renderiza em alta resolucao para melhor OCR
            mat = fitz.Matrix(2.5, 2.5)  # zoom 2.5x = ~180 DPI
            pix = pagina.get_pixmap(matrix=mat)
            img_bytes = pix.tobytes("png")
            img = Image.open(io.BytesIO(img_bytes))
            # OCR com portugues + ingles
            texto = pytesseract.image_to_string(img, lang="por+eng",
                                                config="--psm 6")
            if texto:
                partes.append(texto)
        doc.close()
        return " ".join(partes)
    except pytesseract.TesseractNotFoundError:
        log_fn("[ERRO] Tesseract nao encontrado. Baixe em:")
        log_fn("[ERRO] https://github.com/UB-Mannheim/tesseract/wiki")
        return ""
    except Exception as e:
        log_fn("[ERRO] Falha no OCR: " + str(e))
        return ""


def processar_xml(caminho_arquivo, cnpj, log_fn):
    try:
        tree = ET.parse(caminho_arquivo)
        root = tree.getroot()
        docnum = ""

        for elem in root.iter():
            tag_local = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag_local.lower() == "xdescserv" and elem.text:
                docnum = extrair_docnum(elem.text)
                if docnum:
                    break

        if not docnum:
            for elem in root.iter():
                if elem.text and "DOCNUM" in elem.text.upper():
                    docnum = extrair_docnum(elem.text)
                    if docnum:
                        break

        if not docnum:
            log_fn("[AVISO] DOCNUM nao encontrado em: " + os.path.basename(caminho_arquivo))
            return False

        novo_nome = cnpj + "_" + docnum + "_autorizado.xml"
        pasta = os.path.dirname(caminho_arquivo)
        novo_caminho = os.path.join(pasta, novo_nome)

        if os.path.exists(novo_caminho) and novo_caminho != caminho_arquivo:
            log_fn("[AVISO] Arquivo ja existe, pulando: " + novo_nome)
            return False

        os.rename(caminho_arquivo, novo_caminho)
        log_fn("[XML OK] " + os.path.basename(caminho_arquivo) + "  ->  " + novo_nome)
        return True

    except ET.ParseError as e:
        log_fn("[ERRO] XML invalido '" + os.path.basename(caminho_arquivo) + "': " + str(e))
    except Exception as e:
        log_fn("[ERRO] Falha ao processar XML '" + os.path.basename(caminho_arquivo) + "': " + str(e))
    return False


def processar_pdf(caminho_arquivo, cnpj, log_fn):
    if not PDF_DISPONIVEL:
        log_fn("[ERRO] Nenhuma biblioteca PDF disponivel.")
        log_fn("[ERRO] Execute: pip install pdfplumber pymupdf pytesseract Pillow")
        return False

    nome = os.path.basename(caminho_arquivo)
    texto = ""

    # Cascata de extracao de texto
    metodos = [
        ("pdfplumber",  _extrair_texto_pdfplumber),
        ("pymupdf",     _extrair_texto_pymupdf),
        ("PyPDF2",      _extrair_texto_pypdf2),
    ]

    for nome_metodo, fn in metodos:
        t = fn(caminho_arquivo)
        if t and t.strip():
            texto = t
            break

    # Se nenhum metodo extraiu texto, tenta OCR
    if not texto or not texto.strip():
        log_fn("[INFO] PDF sem texto selecionavel em '" + nome + "', tentando OCR...")
        texto = _extrair_texto_ocr(caminho_arquivo, log_fn)

    if not texto or not texto.strip():
        log_fn("[AVISO] Nao foi possivel extrair texto de: " + nome)
        return False

    # Normaliza e busca DOCNUM
    texto_norm = re.sub(r"\s+", " ", texto)
    docnum = extrair_docnum(texto_norm)

    # Tenta com texto sem espacos se falhar
    if not docnum:
        for m in re.finditer(r"DOCNUM", texto, re.IGNORECASE):
            trecho = texto[m.start(): min(len(texto), m.end() + 80)]
            trecho_compacto = re.sub(r"([0-9])\s+([0-9])", r"\1\2", trecho)
            trecho_compacto = re.sub(r"([0-9])\s+([0-9])", r"\1\2", trecho_compacto)
            docnum = extrair_docnum(trecho_compacto)
            if docnum:
                break

    if not docnum:
        log_fn("[AVISO] DOCNUM nao encontrado em: " + nome)
        return False

    novo_nome = cnpj + "_" + docnum + "_pdf.pdf"
    pasta = os.path.dirname(caminho_arquivo)
    novo_caminho = os.path.join(pasta, novo_nome)

    if os.path.exists(novo_caminho) and novo_caminho != caminho_arquivo:
        log_fn("[AVISO] Arquivo ja existe, pulando: " + novo_nome)
        return False

    os.rename(caminho_arquivo, novo_caminho)
    log_fn("[PDF OK] " + nome + "  ->  " + novo_nome)
    return True


def processar_pasta(pasta, cnpj, log_fn, progresso_fn=None):
    arquivos = [
        f for f in os.listdir(pasta)
        if os.path.isfile(os.path.join(pasta, f))
        and f.lower().endswith((".xml", ".pdf"))
    ]

    total = len(arquivos)
    if total == 0:
        log_fn("[INFO] Nenhum arquivo XML ou PDF encontrado na pasta.")
        return 0, 0

    sucesso = 0
    falha = 0

    for i, nome in enumerate(arquivos, 1):
        caminho = os.path.join(pasta, nome)
        ext = os.path.splitext(nome)[1].lower()

        if ext == ".xml":
            ok = processar_xml(caminho, cnpj, log_fn)
        elif ext == ".pdf":
            ok = processar_pdf(caminho, cnpj, log_fn)
        else:
            continue

        if ok:
            sucesso += 1
        else:
            falha += 1

        if progresso_fn:
            progresso_fn(i / total * 100)

    return sucesso, falha


# ====================================================================
#  INTERFACE GRAFICA (Tkinter)
# ====================================================================

AZUL_ESCURO  = "#0D1B2A"
AZUL_MEDIO   = "#1B3A5C"
AZUL_CLARO   = "#2196F3"
AZUL_BRILHO  = "#42A5F5"
VERDE        = "#00C853"
AMARELO      = "#FFD600"
VERMELHO     = "#FF5252"
BRANCO       = "#F0F4F8"
CINZA_TEXTO  = "#B0BEC5"
CINZA_LOG    = "#0A1628"
FONTE_MONO   = ("Consolas", 9)
FONTE_LABEL  = ("Segoe UI", 10)
FONTE_TITULO = ("Segoe UI", 10, "bold")
FONTE_BTN    = ("Segoe UI", 10, "bold")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DOCNUM Extractor v2.0 - Automacao XML/PDF")
        self.configure(bg=AZUL_ESCURO)
        self.resizable(True, True)
        self._centralizar(820, 620)
        self._build_ui()

    def _centralizar(self, w, h):
        self.geometry(str(w) + "x" + str(h))
        self.update_idletasks()
        x = (self.winfo_screenwidth()  - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(str(w) + "x" + str(h) + "+" + str(x) + "+" + str(y))

    def _build_ui(self):
        hdr = tk.Frame(self, bg=AZUL_MEDIO, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="DOCNUM Extractor  v2.0",
                 font=("Segoe UI", 16, "bold"), fg=AZUL_BRILHO, bg=AZUL_MEDIO
                 ).pack(side="left", padx=20)
        tk.Label(hdr, text="Automacao de Renomeacao XML & PDF  |  Suporte a PDF escaneado (OCR)",
                 font=("Segoe UI", 9), fg=CINZA_TEXTO, bg=AZUL_MEDIO
                 ).pack(side="left", padx=4)

        corpo = tk.Frame(self, bg=AZUL_ESCURO)
        corpo.pack(fill="both", expand=True, padx=16, pady=(12, 0))

        # Pasta
        frm_pasta = tk.Frame(corpo, bg=AZUL_ESCURO)
        frm_pasta.pack(fill="x", pady=(0, 8))
        tk.Label(frm_pasta, text="Pasta de Arquivos:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, width=20, anchor="w").pack(side="left")
        self.var_pasta = tk.StringVar()
        tk.Entry(frm_pasta, textvariable=self.var_pasta, font=FONTE_LABEL,
                 bg="#162236", fg=BRANCO, insertbackground=BRANCO,
                 relief="flat", bd=0, highlightthickness=1,
                 highlightbackground=AZUL_MEDIO, highlightcolor=AZUL_CLARO
                 ).pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        self._btn(frm_pasta, "Selecionar Pasta", self._selecionar_pasta, AZUL_CLARO).pack(side="left")

        # CNPJ
        frm_cnpj = tk.Frame(corpo, bg=AZUL_ESCURO)
        frm_cnpj.pack(fill="x", pady=(0, 8))
        tk.Label(frm_cnpj, text="CNPJ:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, width=20, anchor="w").pack(side="left")
        self.var_cnpj = tk.StringVar(value="33000167000101")
        tk.Entry(frm_cnpj, textvariable=self.var_cnpj, font=FONTE_LABEL,
                 bg="#162236", fg=BRANCO, insertbackground=BRANCO, width=22,
                 relief="flat", bd=0, highlightthickness=1,
                 highlightbackground=AZUL_MEDIO, highlightcolor=AZUL_CLARO
                 ).pack(side="left", ipady=6)
        tk.Label(frm_cnpj, text="(somente numeros)",
                 font=("Segoe UI", 9), fg=CINZA_TEXTO, bg=AZUL_ESCURO).pack(side="left", padx=8)

        # Status das bibliotecas
        frm_status = tk.Frame(corpo, bg="#0F2035", pady=6, padx=10)
        frm_status.pack(fill="x", pady=(0, 8))
        tk.Label(frm_status, text="Bibliotecas:", font=FONTE_TITULO,
                 fg=CINZA_TEXTO, bg="#0F2035").pack(side="left", padx=(0, 10))
        libs = [
            ("pdfplumber", PDFPLUMBER_OK),
            ("pymupdf",    PYMUPDF_OK),
            ("PyPDF2",     PYPDF2_OK),
            ("OCR (tess)", OCR_OK),
        ]
        for nome_lib, ok in libs:
            cor = VERDE if ok else VERMELHO
            simbolo = "✔" if ok else "✘"
            tk.Label(frm_status, text=simbolo + " " + nome_lib,
                     font=("Consolas", 9), fg=cor, bg="#0F2035").pack(side="left", padx=8)

        if not OCR_OK:
            tk.Label(frm_status, text="  ← instale para PDFs escaneados",
                     font=("Segoe UI", 8, "italic"), fg=AMARELO, bg="#0F2035").pack(side="left")

        # Progresso
        frm_prog = tk.Frame(corpo, bg=AZUL_ESCURO)
        frm_prog.pack(fill="x", pady=(0, 8))
        tk.Label(frm_prog, text="Progresso:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, width=20, anchor="w").pack(side="left")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("verde.Horizontal.TProgressbar",
                        troughcolor=AZUL_MEDIO, background=VERDE,
                        darkcolor=VERDE, lightcolor=VERDE, bordercolor=AZUL_ESCURO)
        self.progresso = ttk.Progressbar(frm_prog, style="verde.Horizontal.TProgressbar",
                                          orient="horizontal", length=400, mode="determinate")
        self.progresso.pack(side="left", fill="x", expand=True, ipady=3)
        self.lbl_prog = tk.Label(frm_prog, text="0%", font=FONTE_LABEL,
                                  fg=VERDE, bg=AZUL_ESCURO, width=5)
        self.lbl_prog.pack(side="left", padx=6)

        # Log
        tk.Label(corpo, text="Log de Processamento:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, anchor="w").pack(fill="x", pady=(4, 2))
        frm_log = tk.Frame(corpo, bg=CINZA_LOG, highlightthickness=1,
                           highlightbackground=AZUL_MEDIO)
        frm_log.pack(fill="both", expand=True)
        scroll = tk.Scrollbar(frm_log, bg=AZUL_MEDIO, troughcolor=AZUL_ESCURO,
                              activebackground=AZUL_CLARO, bd=0, relief="flat")
        scroll.pack(side="right", fill="y")
        self.txt_log = tk.Text(frm_log, font=FONTE_MONO, bg=CINZA_LOG, fg="#A8D8EA",
                                bd=0, relief="flat", wrap="word", state="disabled",
                                yscrollcommand=scroll.set, padx=8, pady=6,
                                selectbackground=AZUL_MEDIO, insertbackground=BRANCO)
        self.txt_log.pack(fill="both", expand=True)
        scroll.config(command=self.txt_log.yview)
        self.txt_log.tag_config("ok_xml", foreground="#69F0AE")
        self.txt_log.tag_config("ok_pdf", foreground="#40C4FF")
        self.txt_log.tag_config("aviso",  foreground=AMARELO)
        self.txt_log.tag_config("erro",   foreground=VERMELHO)
        self.txt_log.tag_config("info",   foreground=CINZA_TEXTO)
        self.txt_log.tag_config("resumo", foreground=VERDE, font=("Consolas", 9, "bold"))

        # Rodape
        rodape = tk.Frame(self, bg=AZUL_ESCURO, pady=10)
        rodape.pack(fill="x", padx=16)
        self._btn(rodape, "Processar Arquivos", self._iniciar_processamento,
                  VERDE, fg=AZUL_ESCURO).pack(side="left", padx=(0, 8))
        self._btn(rodape, "Abrir Pasta", self._abrir_pasta,
                  AZUL_CLARO).pack(side="left", padx=(0, 8))
        self._btn(rodape, "Limpar Logs", self._limpar_log,
                  "#455A64").pack(side="left", padx=(0, 8))
        self._btn(rodape, "Salvar Log", self._salvar_log,
                  "#455A64").pack(side="left")

        self._log("[INFO] Pronto. Selecione a pasta e clique em Processar Arquivos.")
        if not OCR_OK:
            self._log("[AVISO] OCR nao instalado. PDFs escaneados (sem texto) nao serao processados.")
            self._log("[AVISO] Para habilitar OCR:")
            self._log("[AVISO]   1) pip install pytesseract Pillow pymupdf")
            self._log("[AVISO]   2) Instale o Tesseract: https://github.com/UB-Mannheim/tesseract/wiki")
            self._log("[AVISO]      Na instalacao marque: 'Portuguese' em Additional language data")

    @staticmethod
    def _btn(parent, texto, cmd, cor_bg, fg=BRANCO):
        return tk.Button(parent, text=texto, command=cmd,
                         font=FONTE_BTN, bg=cor_bg, fg=fg,
                         activebackground=AZUL_BRILHO, activeforeground=AZUL_ESCURO,
                         relief="flat", bd=0, padx=12, pady=6, cursor="hand2")

    def _selecionar_pasta(self):
        pasta = filedialog.askdirectory(title="Selecionar pasta de arquivos")
        if pasta:
            self.var_pasta.set(pasta)
            self._log("[INFO] Pasta selecionada: " + pasta)

    def _abrir_pasta(self):
        pasta = self.var_pasta.get().strip()
        if not pasta or not os.path.isdir(pasta):
            messagebox.showwarning("Aviso", "Selecione uma pasta valida primeiro.")
            return
        try:
            if os.name == "nt":
                os.startfile(pasta)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", pasta])
            else:
                subprocess.Popen(["xdg-open", pasta])
        except Exception as e:
            messagebox.showerror("Erro", "Nao foi possivel abrir a pasta:\n" + str(e))

    def _limpar_log(self):
        self.txt_log.config(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.config(state="disabled")
        self.progresso["value"] = 0
        self.lbl_prog.config(text="0%")

    def _salvar_log(self):
        conteudo = self.txt_log.get("1.0", "end").strip()
        if not conteudo:
            messagebox.showinfo("Log vazio", "Nao ha conteudo para salvar.")
            return
        nome_sugerido = "log_docnum_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".txt"
        caminho = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Arquivo de texto", "*.txt")],
            initialfile=nome_sugerido)
        if caminho:
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(conteudo)
            self._log("[INFO] Log salvo em: " + caminho)

    def _validar(self):
        pasta = self.var_pasta.get().strip()
        cnpj  = self.var_cnpj.get().strip()
        if not pasta:
            messagebox.showerror("Campo obrigatorio", "Selecione uma pasta antes de continuar.")
            return False
        if not os.path.isdir(pasta):
            messagebox.showerror("Pasta invalida", "O caminho nao e uma pasta valida:\n" + pasta)
            return False
        if not cnpj:
            messagebox.showerror("Campo obrigatorio", "Preencha o CNPJ antes de continuar.")
            return False
        if not re.fullmatch(r"\d+", cnpj):
            messagebox.showerror("CNPJ invalido", "O CNPJ deve conter apenas numeros.")
            return False
        return True

    def _set_botoes(self, estado):
        for widget in self.winfo_children():
            if isinstance(widget, tk.Frame):
                for w in widget.winfo_children():
                    if isinstance(w, tk.Button):
                        w.config(state=estado)

    def _iniciar_processamento(self):
        if not self._validar():
            return
        self._set_botoes("disabled")
        pasta = self.var_pasta.get().strip()
        cnpj  = self.var_cnpj.get().strip()
        self._log("\n[INFO] -- Iniciando processamento --")
        self._log("[INFO] Pasta : " + pasta)
        self._log("[INFO] CNPJ  : " + cnpj)
        threading.Thread(target=self._executar, args=(pasta, cnpj), daemon=True).start()

    def _executar(self, pasta, cnpj):
        def log(msg): self.after(0, self._log, msg)
        def prog(val): self.after(0, self._set_prog, val)
        sucesso, falha = processar_pasta(pasta, cnpj, log, prog)
        def finalizar():
            self._log("\n[RESUMO] " + str(sucesso) + " arquivo(s) renomeado(s)  |  "
                      + str(falha) + " ignorado(s)/com erro")
            self._set_prog(100)
            self._set_botoes("normal")
        self.after(0, finalizar)

    def _log(self, msg):
        msg_upper = msg.upper()
        if   "[XML OK]"  in msg_upper: tag = "ok_xml"
        elif "[PDF OK]"  in msg_upper: tag = "ok_pdf"
        elif "[AVISO]"   in msg_upper: tag = "aviso"
        elif "[ERRO]"    in msg_upper: tag = "erro"
        elif "[RESUMO]"  in msg_upper: tag = "resumo"
        else:                          tag = "info"
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", msg + "\n", tag)
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def _set_prog(self, valor):
        self.progresso["value"] = valor
        self.lbl_prog.config(text=str(int(valor)) + "%")


# ====================================================================
#  ENTRY POINT
# ====================================================================

if __name__ == "__main__":
    if not PDF_DISPONIVEL:
        root_tmp = tk.Tk()
        root_tmp.withdraw()
        messagebox.showwarning(
            "Dependencias ausentes",
            "Nenhuma biblioteca PDF encontrada.\n\n"
            "Instale com:\n  pip install pdfplumber pymupdf pytesseract Pillow\n\n"
            "Para PDFs escaneados tambem instale o Tesseract OCR:\n"
            "https://github.com/UB-Mannheim/tesseract/wiki"
        )
        root_tmp.destroy()

    app = App()
    app.mainloop()
