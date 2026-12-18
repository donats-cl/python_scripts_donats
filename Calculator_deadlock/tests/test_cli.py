from calc import cli


def test_cli_show_ability_all(capsys):
    code = cli.main(
        ["show", "--hero", "Infernus", "--items", "Extra Spirit", "--ability", "all"]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "total_damage" in out


def test_cli_compare(capsys):
    code = cli.main(
        [
            "compare",
            "--hero",
            "Infernus",
            "--a",
            "Extra Spirit",
            "--b",
            "Extended Magazine,Rapid Rounds",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "delta" in out
    assert "total_damage" in out


def test_cli_optimize(capsys):
    code = cli.main(
        ["optimize", "--hero", "Infernus", "--budget", "5000", "--restarts", "1"]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "score=" in out


def test_cli_unknown_hero(capsys):
    code = cli.main(["show", "--hero", "NoSuchHero", "--items", "Extra Spirit"])
    err = capsys.readouterr().err
    assert code == 2
    assert "error" in err
