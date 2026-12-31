from dyrel import A_FEW, NOT_MORE, db, query, r, v

db += r.person("polya").sex(False).father("serhii").mother("katya")
db += r.person("vika").sex(False).father("zhenya").mother("ira")
# Us
db += r.person("serhii").sex(True).father("vova").mother("tanya")
db += r.person("ira").sex(False).father("vova").mother("tanya")
db += r.person("lyuda").sex(False).father("yuriy").mother("larisa")
db += r.person("kolya").sex(True).father("yuriy").mother("larisa")
db += r.person("katya").sex(False).father("yura").mother("nadya")
db += r.person("kostya").sex(True).father("yura").mother("nadya")
db += r.person("zhenya").sex(True).father("viktor").mother("irina nik")
# Parents
db += r.person("vova").sex(True).father("senya").mother("anna p")
db += r.person("tanya").sex(False).father("nikolai").mother("shura")
db += r.person("larisa").sex(False).father("nikolai").mother("shura")
db += r.person("yuriy").sex(True).father("kuzmich").mother("sereda")
db += r.person("yura").sex(True).father("d.misha").mother("b.lyuda")
db += r.person("nadya").sex(False).father("ivan").mother("galya")
db += r.person("viktor").sex(True).father(None).mother(None)
db += r.person("irina nik").sex(False).father(None).mother(None)
# Grandparents
db += r.person("senya").sex(True).father(None).mother(None)
db += r.person("anna p").sex(False).father(None).mother(None)
db += r.person("nikolai").sex(True).father(None).mother(None)
db += r.person("shura").sex(False).father(None).mother(None)
db += r.person("kuzmich").sex(True).father(None).mother(None)
db += r.person("sereda").sex(False).father(None).mother(None)
db += r.person("d.misha").sex(True).father(None).mother(None)
db += r.person("b.lyuda").sex(False).father(None).mother(None)
db += r.person("ivan").sex(True).father(None).mother(None)
db += r.person("galya").sex(False).father(None).mother(None)


# Inferred relations

db += r.father(v.Father).child(v.Child) <= (
    # dyrel: body
    r.person(v.Child).sex().father(v.Father).mother(),
)

db += r.mother(v.Mother).child(v.Child) <= (
    # dyrel: body
    r.person(v.Child).sex().father().mother(v.Mother),
)


# Multiple generators, where to start?
db += r.grandparent(v.GP).grandchild(v.GC) <= (
    r.parent(v.GP).child(v.P),
    r.parent(v.P).child(v.GC),
)


# Provisional syntax for modes
db.cardinality[r.parent(-v).child(+v)] = NOT_MORE(2)
db.cardinality[r.parent(+v).child(-v)] = A_FEW


@query(r.person("katya").sex(v.sex).father(v.father).mother(v.mother))
def _katya_parents(added, /, father, mother, **rest):
    print(f"katya's parents are {father} and {mother}")
