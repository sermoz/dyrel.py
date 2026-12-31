from __future__ import annotations

from dyrel import proxy, r, v

FAMILY = {
    # Children
    "polya": (False, "serhii", "katya"),
    "vika": (False, "zhenya", "ira"),
    # Us
    "serhii": (True, "vova", "tanya"),
    "ira": (False, "vova", "tanya"),
    "lyuda": (False, "yuriy", "larisa"),
    "kolya": (True, "yuriy", "larisa"),
    "katya": (False, "yura", "nadya"),
    "kostya": (True, "yura", "nadya"),
    "zhenya": (True, "viktor", "irina nik"),
    # Parents
    "vova": (True, "senya", "anna p"),
    "tanya": (False, "nikolai", "shura"),
    "larisa": (False, "nikolai", "shura"),
    "yuriy": (True, "kuzmich", "sereda"),
    "yura": (True, "d.misha", "b.lyuda"),
    "nadya": (False, "ivan", "galya"),
    "viktor": (True, None, None),
    "irina nik": (False, None, None),
    # Grandparents
    "senya": (True, None, None),
    "anna p": (False, None, None),
    "nikolai": (True, None, None),
    "shura": (False, None, None),
    "kuzmich": (True, None, None),
    "sereda": (False, None, None),
    "d.misha": (True, None, None),
    "b.lyuda": (False, None, None),
    "ivan": (True, None, None),
    "galya": (False, None, None),
}


# r += r.man(v.person) <= (proxy(FAMILY)[v.person][0] == True,)

r += r.father(v.father).child(v.child) <= (
    v.pack == proxy(FAMILY)[v.child],
    (v, v.father, v) == v.pack,
)


r += r.mother(v.mother).child(v.child) <= (
    v.pack == proxy(FAMILY)[v.child],
    (v, v, v.mother) == v.pack,
)


# r += r.parent(v.Parent).child(v.Child) <= (
#     # dyrel: body
#     r.father(v.Parent).child(v.Child),
# )

# r += r.parent(v.Parent).child(v.Child) <= (
#     # dyrel: body
#     r.mother(v.Parent).child(v.Child),
# )
