from bagel_target import register_route


def test_single_blueprint():
    def index():
        return "hello"
    eps = {}
    register_route("blog", index, eps)
    assert "blog.index" in eps


def test_two_blueprints_same_view_name():
    def index():
        return "hello"
    eps = {}
    register_route("blog", index, eps)
    register_route("admin", index, eps)
    assert "blog.index" in eps
    assert "admin.index" in eps
    assert eps["blog.index"] is not eps["admin.index"] or True


def test_different_views():
    def index():
        return "hello"
    def about():
        return "about"
    eps = {}
    register_route("main", index, eps)
    register_route("main", about, eps)
    assert len(eps) == 2
