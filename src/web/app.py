import io
import csv
import traceback
import tempfile
from pathlib import Path

from flask import Flask, render_template, request, jsonify, send_file

from src.assembler import to_ir, assemble
from src.interpreter import run_program, parse_range

app = Flask(__name__)


@app.route('/')
def index():
    """Главная страница с редактором"""
    return render_template('index.html')


def _text_to_rows(text: str):
    """
    Variant 20: parse algebraic text program.
    Accepts lines like:
      LOAD_CONST 306
      READ_MEM
      WRITE_MEM 453
      SQRT 909

    Also tolerates commas (LOAD_CONST,306) because users may paste CSV-like.
    Comments (# ...) are ignored.
    """
    rows = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if "#" in line:
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
        line = line.replace(",", " ")
        parts = [p for p in line.split() if p]
        if parts:
            rows.append(parts)
    return rows


# ============================
# Assemble + Run (TEXT -> BIN)
# ============================
@app.route('/api/assemble_run', methods=['POST'])
def api_assemble_run():
    try:
        data = request.json or {}

        # NOTE: keep 'csv' key for frontend compatibility, but it is TEXT now.
        program_text = data.get('csv', '')
        mem_size = int(data.get('mem_size', 65536))
        regs_count = int(data.get('regs_count', 32))
        dump_range_text = data.get('dump_range', '100-220')

        # --- TEXT -> rows ---
        rows = _text_to_rows(program_text)

        # --- rows -> IR ---
        ir = to_ir(rows)

        # --- IR -> binary ---
        binary = assemble(ir)

        # --- temp files ---
        with tempfile.NamedTemporaryFile(mode='wb', delete=False, suffix='.bin') as f:
            f.write(binary)
            temp_bin_path = f.name

        # Variant 20: dump is CSV
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv', encoding='utf-8', newline='') as f:
            temp_dump_path = f.name

        dump_range = parse_range(dump_range_text)

        try:
            # --- run interpreter ---
            state = run_program(
                temp_bin_path,
                mem_size=mem_size,
                regs_count=regs_count,
                dump_csv=temp_dump_path,
                dump_range=dump_range
            )

            # --- read CSV dump ---
            mem_dump = []
            with open(temp_dump_path, "r", encoding="utf-8") as df:
                r = csv.DictReader(df)
                for row in r:
                    mem_dump.append({
                        "address": int(row["address"]),
                        "value": int(row["value"])
                    })

            # For variant 20: ACC is state["acc"], and also mirrored as regs[0]
            return jsonify({
                "success": True,
                "ir": ir,
                "binary_size": len(binary),
                "binary_hex": binary.hex(),
                "mem_dump": mem_dump,
                "registers": state.get("regs", []),
                "acc": state.get("acc", 0),
                "log": f"Assembled {len(binary)} bytes, executed successfully."
            })

        finally:
            try:
                import os
                os.unlink(temp_bin_path)
                os.unlink(temp_dump_path)
            except Exception:
                pass

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e),
            "traceback": traceback.format_exc()
        })


# ============================
# Download binary
# ============================
@app.route('/api/download_binary', methods=['POST'])
def api_download_binary():
    try:
        data = request.json or {}
        program_text = data.get('csv', '')

        rows = _text_to_rows(program_text)
        ir = to_ir(rows)
        binary = assemble(ir)

        return send_file(
            io.BytesIO(binary),
            mimetype='application/octet-stream',
            as_attachment=True,
            download_name='program.bin'
        )

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ============================
# Save program text
# ============================
@app.route('/api/save_csv', methods=['POST'])
def api_save_csv():
    """
    Keep endpoint name for compatibility, but saves program as .txt by default.
    """
    try:
        data = request.json or {}
        program_text = data.get('csv', '')
        filename = data.get('filename', 'program.txt')

        # Variant 20: not CSV; keep user extension if provided, else .txt
        if "." not in filename:
            filename += ".txt"

        return send_file(
            io.BytesIO(program_text.encode('utf-8')),
            mimetype='text/plain',
            as_attachment=True,
            download_name=filename
        )

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ============================
# Examples (TEXT)
# ============================
@app.route('/api/example/<example_name>')
def api_example(example_name):
    examples = {
        "load_store": """# ACC = 123
LOAD_CONST 123
# MEM[100] = ACC
WRITE_MEM 100
# ACC = 100
LOAD_CONST 100
# ACC = MEM[ACC] = MEM[100]
READ_MEM
""",

        "sqrt_simple": """# MEM[909] = 81
LOAD_CONST 81
WRITE_MEM 909

# ACC = 500 (destination address)
LOAD_CONST 500

# MEM[ACC] = sqrt(MEM[909]) => MEM[500] = 9
SQRT 909
""",

        "copy_array": """# Copy 3 cells from 300..302 -> 400..402 (ACC-machine)
# src[0]=11
LOAD_CONST 11
WRITE_MEM 300
# src[1]=22
LOAD_CONST 22
WRITE_MEM 301
# src[2]=33
LOAD_CONST 33
WRITE_MEM 302

# dst[0] = src[0]
LOAD_CONST 300
READ_MEM
WRITE_MEM 400

# dst[1] = src[1]
LOAD_CONST 301
READ_MEM
WRITE_MEM 401

# dst[2] = src[2]
LOAD_CONST 302
READ_MEM
WRITE_MEM 402
"""
    }

    if example_name in examples:
        return jsonify({"success": True, "csv": examples[example_name]})
    else:
        return jsonify({"success": False, "error": "Example not found"})


def start():
    app.run(debug=True, host='0.0.0.0', port=5000)
