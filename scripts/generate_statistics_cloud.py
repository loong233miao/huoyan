import random
from pathlib import Path


def generate():
    rng = random.Random(7316)
    rows = []
    for count, center, spread in [
        (155, (-7, 7, 23), (5.7, 2.8, 3.8)),
        (205, (13, 21, 34), (5.5, 3.8, 4.3)),
        (180, (33, 10, 45), (6.2, 3.0, 5.1)),
    ]:
        for _ in range(count):
            along, across, vertical = (max(-2.5, min(2.5, rng.gauss(0, 1))) for _ in range(3))
            values = (
                center[0] + spread[0] * along,
                center[1] + spread[1] * (across + 0.27 * along),
                center[2] + spread[2] * (vertical + 0.53 * along),
            )
            rows.append(" ".join(f"{value:.3f}" for value in values))

    header = ["ply", "format ascii 1.0", "comment synthetic data: revenue growth, operating cash margin, gross margin (%)",
              f"element vertex {len(rows)}", "property float x", "property float y", "property float z", "end_header"]
    target = Path(__file__).resolve().parents[1] / "web" / "statistics-cloud.ply"
    target.write_text("\n".join(header + rows) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    generate()
