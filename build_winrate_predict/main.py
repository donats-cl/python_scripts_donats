"""Deadlock build winrate predictor - CLI.

  python main.py items [filter]          list purchasable item names/ids
  python main.py fetch  <hero>           fetch raw matches (1 SQL call, cached)
  python main.py train  <hero>           train the linear model
  python main.py predict <hero> --items "Item A, Item B, ..."

Examples:
  python main.py fetch Wraith
  python main.py train Wraith
  python main.py predict Wraith --items "Monster Rounds, Extended Magazine"
"""
import argparse

import deadlock_api as api
import fetch_data
import model


def cmd_items(args):
    by_name, by_id = api.shop_items()
    names = sorted(by_name)
    if args.filter:
        names = [n for n in names if args.filter.lower() in n]
    for n in names:
        print(f"{by_id[by_name[n]]:>12}  {n}")
    print(f"\n{len(names)} item(s)")


def cmd_fetch(args):
    fetch_data.fetch_hero(args.hero, limit=args.limit, force=args.force)


def cmd_train(args):
    model.train(args.hero, C=args.C)


def cmd_predict(args):
    by_name, by_id = api.shop_items()
    names = [s.strip() for s in args.items.split(",") if s.strip()]
    ids, missing = [], []
    for n in names:
        iid = by_name.get(n.lower())
        (ids if iid is not None else missing).append(iid if iid is not None else n)
    if missing:
        print("Unknown item names (skipped): " + ", ".join(missing))
    if not ids:
        raise SystemExit("No valid items given. Try: python main.py items")

    p, base, known, unknown = model.predict(args.hero, ids)
    winrates = model.item_winrates(args.hero)
    coefs, _ = model.model_coefs(args.hero)

    print(f"\nHero: {args.hero}")
    print(f"Predicted winrate: {p * 100:.1f}%"
          f"   baseline: {base * 100:.1f}%"
          f"   delta: {(p - base) * 100:+.1f} pts\n")
    print(f"{'item':<28}{'matches':>9}{'winrate':>9}{'dWin':>7}{'coef':>7}")
    print("-" * 60)
    for iid in known:
        n, wr = winrates.get(iid, (0, None))
        coef = coefs.get(iid, float("nan"))
        wr_s = f"{wr * 100:.1f}%" if wr is not None else "-"
        dwin = f"{(wr - base) * 100:+.1f}" if wr is not None else "-"
        print(f"{by_id.get(iid, str(iid)):<28}{n:>9}{wr_s:>9}{dwin:>7}{coef:>7.2f}")
    print("-" * 60)
    print("winrate/dWin = винрейт предмета и разница с базой (маргинально, без остального билда)")
    print("coef         = вклад В МОДЕЛИ при остальных предметах; |coef| < 0.2 ~ шум")


def cmd_top(args):
    _, by_id = api.shop_items()
    winrates = model.item_winrates(args.hero)
    coefs, base = model.model_coefs(args.hero)

    rows = [(iid, n, wr) for iid, (n, wr) in winrates.items() if n >= args.min]
    if args.sort == "matches":
        # primary: matches (desc), secondary: winrate (respects --worst)
        rows.sort(key=lambda r: r[2], reverse=not args.worst)
        rows.sort(key=lambda r: r[1], reverse=True)
    else:
        rows.sort(key=lambda r: r[2], reverse=not args.worst)
    rows = rows[:args.limit]

    title = "худшие" if args.worst else "лучшие"
    print(f"Hero: {args.hero}   baseline: {base * 100:.1f}%   "
          f"min matches={args.min}   sort={args.sort}   {title} {len(rows)}")
    print(f"{'item':<28}{'matches':>9}{'winrate':>9}{'dWin':>7}{'coef':>7}")
    print("-" * 60)
    for iid, n, wr in rows:
        coef = coefs.get(iid, float("nan"))
        print(f"{by_id.get(iid, str(iid)):<28}{n:>9}{wr * 100:>8.1f}%"
              f"{(wr - base) * 100:>+7.1f}{coef:>7.2f}")
    print("-" * 60)


def main():
    ap = argparse.ArgumentParser(description="Deadlock build winrate predictor")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("items", help="list shop items")
    p.add_argument("filter", nargs="?", default="")
    p.set_defaults(func=cmd_items)

    p = sub.add_parser("fetch", help="fetch raw matches for a hero")
    p.add_argument("hero")
    p.add_argument("--limit", type=int, default=fetch_data.LIMIT)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("train", help="train the model for a hero")
    p.add_argument("hero")
    p.add_argument("--C", type=float, default=1.0)
    p.set_defaults(func=cmd_train)

    p = sub.add_parser("predict", help="predict winrate for a build")
    p.add_argument("hero")
    p.add_argument("--items", required=True, help="comma separated item names")
    p.set_defaults(func=cmd_predict)

    p = sub.add_parser("top", help="rank items by winrate")
    p.add_argument("hero")
    p.add_argument("--min", type=int, default=50, help="min matches for an item")
    p.add_argument("--limit", type=int, default=20, help="how many items to show")
    p.add_argument("--worst", action="store_true", help="show worst instead of best")
    p.add_argument("--sort", choices=["winrate", "matches"], default="winrate",
                   help="winrate (default) or matches, then winrate")
    p.set_defaults(func=cmd_top)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
