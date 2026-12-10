#!/usr/bin/env python3
r"""
Applies the PedHub bridge to a MenyooSP source folder.

Usage:   python apply_pedhub_patch.py "C:\path\to\MenyooSP"     (the folder that contains 'Solution')

What it changes (5 files, all marked with 'PedHub'):
  Scripting/Model.h / Model.cpp            + Model::EnsureStreamed()  (asks the PedHub resource to load a ped)
  Submenus/PedModelChanger.cpp             Favourites list shows ALL peds; picking one loads it first
  Submenus/Spooner/EntityManagement.cpp    Spooner "add ped" loads it first
  Submenus/Bodyguards/BodyguardSpawn.cpp   Bodyguard ped loads it first
Safe to run twice (it skips files that are already patched).
"""
import os, sys

def rd(p):
    raw = open(p, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    if bom:
        raw = raw[3:]
    txt = raw.decode("utf-8")
    crlf = "\r\n" in txt
    return txt.replace("\r\n", "\n"), crlf, bom

def wr(p, txt, crlf, bom):
    if crlf:
        txt = txt.replace("\n", "\r\n")
    data = txt.encode("utf-8")
    open(p, "wb").write((b"\xef\xbb\xbf" if bom else b"") + data)

def once(txt, old, new, label):
    n = txt.count(old)
    if n != 1:
        raise SystemExit(f"!! anchor for '{label}' found {n} times (expected 1). "
                         f"Your MenyooSP version differs - send me that file.")
    return txt.replace(old, new)

def patch(root, rel, steps):
    p = os.path.join(root, "Solution", "source", *rel.split("/"))
    if not os.path.exists(p):
        raise SystemExit(f"!! file not found: {p}")
    txt, crlf, bom = rd(p)
    if "PedHub" in txt:
        print(f"  already patched: {rel}")
        return
    for fn in steps:
        txt = fn(txt)
    wr(p, txt, crlf, bom)
    print(f"  patched: {rel}")

# ---------------------------------------------------------------- Model.h
def model_h(t):
    return once(t,
        "\t\tbool IsInCdImage() const noexcept;\n",
        "\t\tbool IsInCdImage() const noexcept;\n"
        "\t\t// PedHub: if the model is not registered yet, ask the PedHub FiveM resource to load it and wait.\n"
        "\t\tbool EnsureStreamed(DWORD timeOut = 25000) const;\n", "Model.h")

# ---------------------------------------------------------------- Model.cpp
def model_cpp(t):
    return once(t,
        "\tbool Model::IsInCdImage() const noexcept\n"
        "\t{\n"
        "\t\treturn IS_MODEL_IN_CDIMAGE(this->hash) != 0;\n"
        "\t}\n",
        "\tbool Model::IsInCdImage() const noexcept\n"
        "\t{\n"
        "\t\treturn IS_MODEL_IN_CDIMAGE(this->hash) != 0;\n"
        "\t}\n"
        "\t// PedHub bridge. The request is sent through an integer decorator on the player ped\n"
        "\t// (\"pedhub_req\") that the PedHub Lua resource polls. Lua then asks the server to start the\n"
        "\t// ped resource; once the model is registered IS_MODEL_IN_CDIMAGE becomes true and we continue.\n"
        "\tbool Model::EnsureStreamed(DWORD timeOut) const\n"
        "\t{\n"
        "\t\tif (IS_MODEL_IN_CDIMAGE(this->hash)) return true;\n"
        "\t\tDECOR_REGISTER(\"pedhub_req\", 3);\n"
        "\t\tconst DWORD start = GetTickCount();\n"
        "\t\tDWORD lastSend = 0;\n"
        "\t\twhile (GetTickCount() - start < timeOut)\n"
        "\t\t{\n"
        "\t\t\tif (IS_MODEL_IN_CDIMAGE(this->hash)) break;\n"
        "\t\t\tif (lastSend == 0 || GetTickCount() - lastSend > 2000)\n"
        "\t\t\t{\n"
        "\t\t\t\tDECOR_SET_INT(PLAYER_PED_ID(), \"pedhub_req\", static_cast<int>(this->hash));\n"
        "\t\t\t\tlastSend = GetTickCount();\n"
        "\t\t\t}\n"
        "\t\t\tWAIT(50);\n"
        "\t\t}\n"
        "\t\tif (DECOR_EXIST_ON(PLAYER_PED_ID(), \"pedhub_req\")) DECOR_REMOVE(PLAYER_PED_ID(), \"pedhub_req\");\n"
        "\t\treturn IS_MODEL_IN_CDIMAGE(this->hash) != 0;\n"
        "\t}\n", "Model.cpp")

# ---------------------------------------------------------------- PedModelChanger.cpp
def pmc(t):
    # 1) flag + RAII helper, placed right after 'namespace sub {'
    t = once(t, "namespace sub\n{\n\tnamespace PedFavourites\n\t{\n",
        "namespace sub\n{\n"
        "\t// PedHub: while true, AddModelOption lists models even if they are not streamed in yet.\n"
        "\tstatic bool g_pedHubShowUnstreamed = false;\n"
        "\tstruct PedHubShowAll\n"
        "\t{\n"
        "\t\tPedHubShowAll() { g_pedHubShowUnstreamed = true; }\n"
        "\t\t~PedHubShowAll() { g_pedHubShowUnstreamed = false; }\n"
        "\t};\n\n"
        "\tnamespace PedFavourites\n\t{\n", "flag")
    # 2) favourites list shows everything
    t = once(t, "\t\t\t\tAddBreak(\"---Added Ped Models---\");\n",
        "\t\t\t\tAddBreak(\"---Added Ped Models---\");\n"
        "\t\t\t\tPedHubShowAll pedHubShowAll; // PedHub: show every favourite, loaded or not\n", "favlist")
    # 3) ChangeModel loads on demand
    t = once(t,
        "\tvoid ChangeModel(GTAmodel::Model model)\n\t{\n\t\tif (model.IsInCdImage())\n\t\t{\n\t\t\tif (model.Load(4000))\n",
        "\tvoid ChangeModel(GTAmodel::Model model)\n\t{\n\t\tif (model.EnsureStreamed()) // PedHub\n\t\t{\n\t\t\tif (model.Load(8000))\n", "ChangeModel")
    # 4) AddModelOption shows unstreamed favourites
    t = once(t,
        "\tvoid AddModelOption(const std::string& text, const GTAmodel::Model& model, bool* extraOptionCode, int tickTrue)\n\t{\n\t\tif (model.IsInCdImage())\n",
        "\tvoid AddModelOption(const std::string& text, const GTAmodel::Model& model, bool* extraOptionCode, int tickTrue)\n\t{\n\t\tif (model.IsInCdImage() || g_pedHubShowUnstreamed) // PedHub\n", "AddModelOption")
    return t

# ---------------------------------------------------------------- EntityManagement.cpp (Spooner add ped)
def em(t):
    marker = "Failed to spawn ped, invalid model"
    i = t.find(marker)
    if i < 0 or t.count(marker) != 1:
        raise SystemExit("!! Spooner AddPed anchor not found exactly once")
    old = "if (!model.IsInCdImage())"
    j = t.rfind(old, 0, i)
    if j < 0 or i - j > 400:
        raise SystemExit("!! Spooner AddPed check not found next to the error text")
    return t[:j] + "if (!model.EnsureStreamed()) // PedHub" + t[j + len(old):]

# ---------------------------------------------------------------- BodyguardSpawn.cpp
def bg(t):
    return once(t, "\t\tif (!model.IsInCdImage())\n\t\t\treturn;\n\n\t\tif (!model.Load(4000))",
                   "\t\tif (!model.EnsureStreamed()) // PedHub\n\t\t\treturn;\n\n\t\tif (!model.Load(4000))", "Bodyguard")

def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    root = sys.argv[1].strip('"')
    if not os.path.isdir(os.path.join(root, "Solution", "source")):
        raise SystemExit("!! that folder has no Solution\\source - give the MenyooSP root folder")
    print("Patching", root)
    patch(root, "Scripting/Model.h", [model_h])
    patch(root, "Scripting/Model.cpp", [model_cpp])
    patch(root, "Submenus/PedModelChanger.cpp", [pmc])
    patch(root, "Submenus/Spooner/EntityManagement.cpp", [em])
    patch(root, "Submenus/Bodyguards/BodyguardSpawn.cpp", [bg])
    print("\nDONE. Now build Release|x64 (see BUILD_GUIDE.txt) and replace your Menyoo.asi.")

if __name__ == "__main__":
    main()
