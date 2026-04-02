"""
====================================================================
  AUTOMACAO DE RENOMEACAO DE ARQUIVOS XML e PDF - DOCNUM EXTRACTOR
  Versao: 1.2
  Dependencias: pip install PyPDF2
  (xml.etree.ElementTree e tkinter ja vem com Python)

  Estrutura real dos arquivos:
  - XML: DOCNUM esta no texto da tag <xDescServ>, ex:
         "DOCNUM: 0068997291-SUB - FERRAMENTAS ANM ..."
  - PDF: DOCNUM aparece em texto corrido, ex:
         "DOCNUM 0069028084SUB  EQUIPE DE GEODESIA"
  O sufixo pode ser "-SUB" (com hifen) ou "SUB" (colado).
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

# Garante saida UTF-8 no terminal Windows
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Tenta importar PyPDF2
try:
    import PyPDF2
    PDF_DISPONIVEL = True
except ImportError:
    PDF_DISPONIVEL = False


# ====================================================================
#  LOGICA DE NEGOCIO
# ====================================================================

# Padrao unico reutilizado para XML e PDF:
# DOCNUM seguido de separador opcional (:, -, espaco) e o numero,
# que pode terminar com -SUB ou SUB (com ou sem hifen).
# Exemplos cobertos:
#   DOCNUM: 0068997291-SUB
#   DOCNUM 0069028084SUB
#   DOCNUM: 0069028084
PADRAO_DOCNUM = re.compile(
    r"DOCNUM\s*[:\-]?\s*([0-9]+)\s*(\-?SUB)?",
    re.IGNORECASE
)


def extrair_docnum(texto):
    """
    Extrai e retorna apenas os digitos do DOCNUM a partir de um texto.
    Remove separador e sufixo SUB automaticamente.
    Retorna string vazia se nao encontrar.
    """
    match = PADRAO_DOCNUM.search(texto)
    if not match:
        return ""
    return match.group(1).strip()  # apenas os digitos, sem SUB


def processar_xml(caminho_arquivo, cnpj, log_fn):
    """
    Le o XML, busca o DOCNUM no texto da tag <xDescServ> (ou qualquer tag),
    e renomeia para: CNPJ_DOCNUM_autorizado.xml
    """
    try:
        tree = ET.parse(caminho_arquivo)
        root = tree.getroot()

        docnum = ""

        # 1a tentativa: procura especificamente na tag xDescServ
        for elem in root.iter():
            tag_local = elem.tag.split("}")[-1] if "}" in elem.tag else elem.tag
            if tag_local.lower() == "xdescserv" and elem.text:
                docnum = extrair_docnum(elem.text)
                if docnum:
                    break

        # 2a tentativa: varre todas as tags procurando DOCNUM no texto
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
    """
    Le o PDF, busca o DOCNUM no texto extraido e renomeia para:
    CNPJ_DOCNUMpdf.pdf
    """
    if not PDF_DISPONIVEL:
        log_fn("[ERRO] PyPDF2 nao instalado. Execute: pip install PyPDF2")
        return False

    try:
        partes = []
        with open(caminho_arquivo, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for pagina in reader.pages:
                try:
                    t = pagina.extract_text()
                    if t:
                        partes.append(t)
                except Exception:
                    pass

        texto = " ".join(partes)
        # Normaliza multiplos espacos e quebras de linha
        texto = re.sub(r"\s+", " ", texto)

        docnum = extrair_docnum(texto)

        if not docnum:
            log_fn("[AVISO] DOCNUM nao encontrado em: " + os.path.basename(caminho_arquivo))
            return False

        novo_nome = cnpj + "_" + docnum + "_pdf.pdf"
        pasta = os.path.dirname(caminho_arquivo)
        novo_caminho = os.path.join(pasta, novo_nome)

        if os.path.exists(novo_caminho) and novo_caminho != caminho_arquivo:
            log_fn("[AVISO] Arquivo ja existe, pulando: " + novo_nome)
            return False

        os.rename(caminho_arquivo, novo_caminho)
        log_fn("[PDF OK] " + os.path.basename(caminho_arquivo) + "  ->  " + novo_nome)
        return True

    except Exception as e:
        log_fn("[ERRO] Falha ao processar PDF '" + os.path.basename(caminho_arquivo) + "': " + str(e))
    return False


def processar_pasta(pasta, cnpj, log_fn, progresso_fn=None):
    """Percorre todos os arquivos da pasta e processa XML e PDF."""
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
        self.title("DOCNUM Extractor - Automacao XML/PDF")
        self.configure(bg=AZUL_ESCURO)
        self.resizable(True, True)
        self._centralizar(800, 580)
        self._build_ui()

    def _centralizar(self, w, h):
        self.geometry(str(w) + "x" + str(h))
        self.update_idletasks()
        x = (self.winfo_screenwidth()  - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(str(w) + "x" + str(h) + "+" + str(x) + "+" + str(y))

    def _build_ui(self):
        # Cabecalho
        hdr = tk.Frame(self, bg=AZUL_MEDIO, pady=12)
        hdr.pack(fill="x")
        tk.Label(
            hdr, text="DOCNUM Extractor",
            font=("Segoe UI", 16, "bold"), fg=AZUL_BRILHO, bg=AZUL_MEDIO
        ).pack(side="left", padx=20)
        tk.Label(
            hdr, text="Automacao de Renomeacao XML & PDF",
            font=("Segoe UI", 10), fg=CINZA_TEXTO, bg=AZUL_MEDIO
        ).pack(side="left", padx=4)

        # Corpo
        corpo = tk.Frame(self, bg=AZUL_ESCURO)
        corpo.pack(fill="both", expand=True, padx=16, pady=(12, 0))

        # Linha 1 - Pasta
        frm_pasta = tk.Frame(corpo, bg=AZUL_ESCURO)
        frm_pasta.pack(fill="x", pady=(0, 8))
        tk.Label(frm_pasta, text="Pasta de Arquivos:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, width=20, anchor="w").pack(side="left")
        self.var_pasta = tk.StringVar()
        tk.Entry(
            frm_pasta, textvariable=self.var_pasta, font=FONTE_LABEL,
            bg="#162236", fg=BRANCO, insertbackground=BRANCO,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=AZUL_MEDIO, highlightcolor=AZUL_CLARO
        ).pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        self._btn(frm_pasta, "Selecionar Pasta", self._selecionar_pasta, AZUL_CLARO).pack(side="left")

        # Linha 2 - CNPJ
        frm_cnpj = tk.Frame(corpo, bg=AZUL_ESCURO)
        frm_cnpj.pack(fill="x", pady=(0, 8))
        tk.Label(frm_cnpj, text="CNPJ:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, width=20, anchor="w").pack(side="left")
        self.var_cnpj = tk.StringVar(value="33000167000101")
        tk.Entry(
            frm_cnpj, textvariable=self.var_cnpj, font=FONTE_LABEL,
            bg="#162236", fg=BRANCO, insertbackground=BRANCO, width=22,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=AZUL_MEDIO, highlightcolor=AZUL_CLARO
        ).pack(side="left", ipady=6)
        tk.Label(frm_cnpj, text="(somente numeros)",
                 font=("Segoe UI", 9), fg=CINZA_TEXTO, bg=AZUL_ESCURO).pack(side="left", padx=8)

        # Barra de progresso
        frm_prog = tk.Frame(corpo, bg=AZUL_ESCURO)
        frm_prog.pack(fill="x", pady=(0, 8))
        tk.Label(frm_prog, text="Progresso:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, width=20, anchor="w").pack(side="left")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "verde.Horizontal.TProgressbar",
            troughcolor=AZUL_MEDIO, background=VERDE,
            darkcolor=VERDE, lightcolor=VERDE, bordercolor=AZUL_ESCURO
        )
        self.progresso = ttk.Progressbar(
            frm_prog, style="verde.Horizontal.TProgressbar",
            orient="horizontal", length=400, mode="determinate"
        )
        self.progresso.pack(side="left", fill="x", expand=True, ipady=3)
        self.lbl_prog = tk.Label(frm_prog, text="0%", font=FONTE_LABEL,
                                  fg=VERDE, bg=AZUL_ESCURO, width=5)
        self.lbl_prog.pack(side="left", padx=6)

        # Area de log
        tk.Label(corpo, text="Log de Processamento:", font=FONTE_TITULO,
                 fg=BRANCO, bg=AZUL_ESCURO, anchor="w").pack(fill="x", pady=(4, 2))

        frm_log = tk.Frame(corpo, bg=CINZA_LOG, highlightthickness=1,
                           highlightbackground=AZUL_MEDIO)
        frm_log.pack(fill="both", expand=True)

        scroll = tk.Scrollbar(frm_log, bg=AZUL_MEDIO, troughcolor=AZUL_ESCURO,
                              activebackground=AZUL_CLARO, bd=0, relief="flat")
        scroll.pack(side="right", fill="y")

        self.txt_log = tk.Text(
            frm_log, font=FONTE_MONO, bg=CINZA_LOG, fg="#A8D8EA",
            bd=0, relief="flat", wrap="word", state="disabled",
            yscrollcommand=scroll.set, padx=8, pady=6,
            selectbackground=AZUL_MEDIO, insertbackground=BRANCO
        )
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
        self._log("[INFO] Estrutura esperada:")
        self._log("[INFO]   XML -> tag <xDescServ> contendo: DOCNUM: 0068997291-SUB ...")
        self._log("[INFO]   PDF -> texto corrido contendo:   DOCNUM 0069028084SUB ...")

    @staticmethod
    def _btn(parent, texto, cmd, cor_bg, fg=BRANCO):
        return tk.Button(
            parent, text=texto, command=cmd,
            font=FONTE_BTN, bg=cor_bg, fg=fg,
            activebackground=AZUL_BRILHO, activeforeground=AZUL_ESCURO,
            relief="flat", bd=0, padx=12, pady=6, cursor="hand2"
        )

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
            initialfile=nome_sugerido
        )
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
        def log(msg):
            self.after(0, self._log, msg)
        def prog(val):
            self.after(0, self._set_prog, val)

        sucesso, falha = processar_pasta(pasta, cnpj, log, prog)

        def finalizar():
            self._log(
                "\n[RESUMO] " + str(sucesso) + " arquivo(s) renomeado(s)  |  "
                + str(falha) + " ignorado(s)/com erro"
            )
            self._set_prog(100)
            self._set_botoes("normal")

        self.after(0, finalizar)

    def _log(self, msg):
        msg_upper = msg.upper()
        if "[XML OK]"  in msg_upper: tag = "ok_xml"
        elif "[PDF OK]" in msg_upper: tag = "ok_pdf"
        elif "[AVISO]"  in msg_upper: tag = "aviso"
        elif "[ERRO]"   in msg_upper: tag = "erro"
        elif "[RESUMO]" in msg_upper: tag = "resumo"
        else:                         tag = "info"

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
            "Dependencia ausente",
            "PyPDF2 nao esta instalado.\n\n"
            "Instale com:\n  pip install PyPDF2\n\n"
            "O processamento de PDFs ficara desabilitado ate a instalacao."
        )
        root_tmp.destroy()

    app = App()
    app.mainloop()
