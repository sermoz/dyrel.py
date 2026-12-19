from dyrel import r

r += r.person("vova").parent_of("serhii")
r += r.person("vova").parent_of("ira")
r += r.person("tanya").parent_("serhii")
r += r.person("tanya").parent_of("ira")


def func_a():
    print("func_a")
    func_b()


def func_b():
    print("func_b")
    func_c()


def func_c():
    print("func_c")
    func_d()


def func_d():
    print(["func_d"])
    print(1 / 0)


func_a()

print("Unreachable code")
