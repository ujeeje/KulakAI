import json
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from agent.decision_gate import get_decision_model_chain
from agent.exceptions import AgentConfigError
from agent.guardrails import MAX_CLARIFICATION_TURNS
from agent.llm_client import build_google_model_candidates
from agent.parser import parse_supplier_whatsapp_reply
from agent.prompts import (
    DEFAULT_DEMO_DEADLINE,
    DEFAULT_DEMO_KITCHEN_ADDRESS,
    DEFAULT_DEMO_KITCHEN_NAME,
)


SAMPLE_CASES = [
    {
        "title": "Kasus 1 · Penawaran Lengkap tapi Stok Parsial (Pemicu Split-PO)",
        "item_name": "Ayam Broiler",
        "requested_qty": 50,
        "unit": "kg",
        "chat": "Siap bos ayam broiler hari ini sisa 30 kilo aja, sekilo 36,5rb ya, ongkir 15rb sampe dapur",
    },
    {
        "title": "Kasus 2 · Info Belum Lengkap (Pemicu Auto-Reply Klarifikasi WA)",
        "item_name": "Beras Medium",
        "requested_qty": 100,
        "unit": "kg",
        "chat": "Ready pak beras mediumnya, harga hari ini 13.500 sekilo",
    },
    {
        "title": "Kasus 3 · Stok Pemasok Habis / Kosong",
        "item_name": "Cabai Merah",
        "requested_qty": 15,
        "unit": "kg",
        "chat": "Waduh maaf pak cabai merah keriting hari ini lagi kosong habis di lapak",
    },
]


class Command(BaseCommand):
    help = "Uji pipeline Google AI Studio (Decision Gate + Text Chain + Guardrails) untuk chat WA pemasok KulakAI."

    def add_arguments(self, parser):
        parser.add_argument(
            "--message",
            "-m",
            type=str,
            default="",
            help="Uji 1 kalimat chat WhatsApp pemasok buatan sendiri.",
        )
        parser.add_argument("--item", type=str, default="Ayam Broiler", help="Nama bahan baku (default: Ayam Broiler).")
        parser.add_argument("--qty", type=float, default=50.0, help="Jumlah kebutuhan bersih (default: 50).")
        parser.add_argument("--unit", type=str, default="kg", help="Satuan bahan (default: kg).")
        parser.add_argument(
            "--max-price",
            type=float,
            default=39000.0,
            help="Batas harga acuan anggaran per satuan (default: 39000).",
        )
        parser.add_argument(
            "--interactive",
            "-i",
            action="store_true",
            help="Mode simulasi chat WA 2 arah di terminal (Anda berperan sebagai Pemasok).",
        )
        parser.add_argument(
            "--model",
            type=str,
            default="",
            help="Override model teks utama Google AI Studio (mis. gemma-4-26b-a4b-it atau gemma-4-31b-it).",
        )
        parser.add_argument(
            "--no-decision",
            action="store_true",
            help="Matikan sementara tahap Gemini Decision Gate (langsung ke model teks).",
        )

    def handle(self, *args, **options):
        override = options["model"] or None
        use_decision = (not options["no_decision"]) and getattr(settings, "GEMINI_ENABLE_DECISION_GATE", True)
        decision_chain = get_decision_model_chain()
        text_chain = build_google_model_candidates(override)
        api_key_set = bool(getattr(settings, "GEMINI_API_KEY", "").strip())

        self.stdout.write(self.style.MIGRATE_HEADING("=== KulakAI · Google AI Studio Agent Tester ==="))
        self.stdout.write("Provider        : Google AI Studio (Murni · Cooldown Cache Aktif)")
        self.stdout.write(f"GEMINI_API_KEY  : {'YA (.env aktif)' if api_key_set else 'BELUM'}")
        self.stdout.write(
            f"Decision Gate   : {' -> '.join(decision_chain) if use_decision else 'DIMATIKAN (--no-decision)'}"
        )
        self.stdout.write(f"Text Chain      : {' -> '.join(text_chain)}\n")

        if options["interactive"]:
            self._run_interactive(
                item_name=options["item"],
                requested_qty=options["qty"],
                unit=options["unit"],
                max_unit_price=options["max_price"],
                override_model=override,
                use_decision_gate=use_decision,
            )
            return

        if options["message"]:
            self._run_single(
                title="Uji Pesan Kustom",
                item_name=options["item"],
                requested_qty=options["qty"],
                unit=options["unit"],
                max_unit_price=options["max_price"],
                chat=options["message"],
                override_model=override,
                use_decision_gate=use_decision,
            )
            return

        self.stdout.write("Menjalankan 3 skenario uji otomatis chat WA pemasok...\n")
        for idx, case in enumerate(SAMPLE_CASES, start=1):
            self._run_single(
                title=case["title"],
                item_name=case["item_name"],
                requested_qty=case["requested_qty"],
                unit=case["unit"],
                chat=case["chat"],
                override_model=override,
                use_decision_gate=use_decision,
            )
            if idx < len(SAMPLE_CASES):
                self.stdout.write("")

        self.stdout.write(
            self.style.SUCCESS(
                "\nSelesai! Tip: jalankan `python manage.py test_agent --interactive` untuk simulasi ngobrol 2 arah."
            )
        )

    def _format_decision_line(self, dv) -> str:
        if not dv:
            return ""
        if dv.action == "SKIPPED":
            return f"  -> [DECISION SKIPPED · {dv.latency_ms}ms] {dv.note}"
        pct = int(dv.confidence * 100)
        return (
            f"  -> [DECISION {dv.model_used} · {dv.latency_ms}ms · in={dv.input_tokens}t/out=0t] "
            f"action={dv.action} ({dv.category} {pct}%)"
        )

    def _run_single(
        self,
        *,
        title,
        item_name,
        requested_qty,
        unit,
        chat,
        override_model,
        max_unit_price=None,
        use_decision_gate=True,
    ):
        self.stdout.write(self.style.HTTP_INFO(f"[{title}]"))
        self.stdout.write(f"  Konteks RFQ  : {item_name} · {requested_qty:g} {unit}")
        self.stdout.write(f'  Chat Pemasok : "{chat}"')
        try:
            result = parse_supplier_whatsapp_reply(
                item_name=item_name,
                requested_qty=requested_qty,
                unit=unit,
                max_unit_price=max_unit_price,
                supplier_message=chat,
                override_model=override_model,
                use_decision_gate=use_decision_gate,
            )
        except AgentConfigError as exc:
            raise CommandError(str(exc)) from exc

        if result.decision_verdict:
            self.stdout.write(self._format_decision_line(result.decision_verdict))
        self.stdout.write(
            self.style.SUCCESS(
                f"  Model Aktif  : {result.model_used} ({result.latency_ms} ms · in={result.input_tokens} tok / out={result.output_tokens} tok)"
            )
        )
        if result.guardrail_triggered:
            self.stdout.write(self.style.WARNING(f"  Guardrail    : DIBLOKIR ({result.guardrail_triggered})"))
        payload = json.dumps(result.data.model_dump(), indent=2, ensure_ascii=False)
        for line in payload.splitlines():
            self.stdout.write(f"  {line}")

    def _run_interactive(
        self,
        *,
        item_name,
        requested_qty,
        unit,
        override_model,
        max_unit_price=None,
        use_decision_gate=True,
    ):
        opening = (
            f"Halo Pak/Bu Pemasok, kami dari {DEFAULT_DEMO_KITCHEN_NAME} "
            f"({DEFAULT_DEMO_KITCHEN_ADDRESS}) menanyakan stok, harga satuan, "
            f"& ongkir untuk {item_name} kebutuhan {requested_qty:g} {unit} kirim besok maks pukul {DEFAULT_DEMO_DEADLINE}."
        )
        history = [{"sender": "AGENT", "text": opening}]
        known_state = {
            "available_qty": None,
            "unit_price": None,
            "shipping_fee": None,
            "can_meet_deadline": None,
            "constraint_issue": None,
        }
        clarification_turns = 0
        total_input_tokens = 0
        total_output_tokens = 0

        self.stdout.write(self.style.WARNING("Mode Simulasi Chat WA 2 Arah (Ketik 'keluar' untuk berhenti)\n"))
        self.stdout.write(f"[AGEN KULAKAI -> WA]: {opening}\n")

        while True:
            try:
                user_msg = input("[ANDA / PEMASOK]   : ").strip()
            except (EOFError, KeyboardInterrupt):
                self.stdout.write("\nSesi interaktif selesai.")
                break

            if not user_msg:
                continue
            if user_msg.lower() in ("keluar", "exit", "quit", "q"):
                self.stdout.write(
                    f"Sesi interaktif selesai (Total token teks sesi: in={total_input_tokens} / out={total_output_tokens})."
                )
                break

            try:
                result = parse_supplier_whatsapp_reply(
                    item_name=item_name,
                    requested_qty=requested_qty,
                    unit=unit,
                    max_unit_price=max_unit_price,
                    known_state=known_state,
                    supplier_message=user_msg,
                    message_history=history,
                    override_model=override_model,
                    use_decision_gate=use_decision_gate,
                )
            except AgentConfigError as exc:
                self.stderr.write(self.style.ERROR(f"Error: {exc}"))
                continue

            d = result.data
            if result.decision_verdict:
                self.stdout.write(self._format_decision_line(result.decision_verdict))
                # Hitung token teks saja bila tidak berhenti di Decision Gate
                if result.decision_verdict.action in ("ALLOW", "SKIPPED"):
                    total_input_tokens += result.input_tokens
                    total_output_tokens += result.output_tokens
            else:
                total_input_tokens += result.input_tokens
                total_output_tokens += result.output_tokens

            if d.intent != "OUT_OF_STOCK":
                if d.available_qty is not None:
                    known_state["available_qty"] = d.available_qty
                if d.unit_price is not None:
                    known_state["unit_price"] = d.unit_price
                if d.shipping_fee is not None:
                    known_state["shipping_fee"] = d.shipping_fee
                if d.can_meet_deadline is not None:
                    known_state["can_meet_deadline"] = d.can_meet_deadline
                known_state["constraint_issue"] = d.constraint_issue

            issue_tag = f" | kendala={d.constraint_issue}" if d.constraint_issue else ""
            deadline_tag = f" | deadline_ok={d.can_meet_deadline}" if d.can_meet_deadline is not None else ""
            self.stdout.write(
                self.style.HTTP_INFO(
                    f"  -> [TEXT {result.model_used} · {result.latency_ms}ms · in={result.input_tokens}t/out={result.output_tokens}t] "
                    f"intent={d.intent} | stok={d.available_qty} | harga={d.unit_price} | ongkir={d.shipping_fee}{deadline_tag}{issue_tag}"
                )
            )
            if result.guardrail_triggered:
                self.stdout.write(
                    self.style.WARNING(f"  -> [GUARDRAIL]: {result.guardrail_triggered}")
                )
                # Untuk kendala operasional (mis. LATE_DELIVERY), tetap catat pesan ke history agar percakapan nyambung!
                if d.constraint_issue:
                    history.append({"sender": "SUPPLIER", "text": user_msg})
            else:
                history.append({"sender": "SUPPLIER", "text": user_msg})

            if d.intent == "NEED_CLARIFICATION" and d.reply_if_incomplete:
                clarification_turns += 1
                if clarification_turns >= MAX_CLARIFICATION_TURNS:
                    self.stdout.write(
                        self.style.ERROR(
                            f"\n[CIRCUIT BREAKER · {MAX_CLARIFICATION_TURNS}x TIDAK VALID] "
                            f"Sesi otomatis dihentikan (Total token teks sesi: in={total_input_tokens} / out={total_output_tokens})."
                        )
                    )
                    break
                self.stdout.write(f"[AGEN KULAKAI -> WA]: {d.reply_if_incomplete}\n")
                if not result.guardrail_triggered or d.constraint_issue:
                    history.append({"sender": "AGENT", "text": d.reply_if_incomplete})
            elif d.intent == "OFFER_COMPLETE":
                qty_val = d.available_qty or 0
                self.stdout.write(
                    self.style.SUCCESS(
                        f"\n[DATA LENGKAP -> MASUK WEB] Stok={qty_val:g} {unit}, "
                        f"Harga=Rp {int(d.unit_price or 0):,}/".replace(",", ".")
                        + f"{unit}, Ongkir=Rp {int(d.shipping_fee or 0):,}".replace(",", ".")
                        + f" (Total token teks sesi: in={total_input_tokens} / out={total_output_tokens})"
                    )
                )
                break
            elif d.intent == "OUT_OF_STOCK":
                self.stdout.write(
                    self.style.WARNING("\n[STOK KOSONG] Agen menandai pemasok tidak tersedia & beralih ke kandidat lain.")
                )
                break
            else:
                self.stdout.write("")
