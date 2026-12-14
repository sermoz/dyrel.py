from dyrel import r

r += r.person("vova").parent_of("serhii")
r += r.person("vova").parent_of("ira")
r += r.person("tanya").parent_("serhii")
r += r.person("tanya").parent_of("ira")


def bad_func():
    if condition]: # type: ignor
        no_body # type: ignore
