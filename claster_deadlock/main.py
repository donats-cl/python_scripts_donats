import json

import polars as pl
from numpy import column_stack
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.metrics.pairwise import euclidean_distances
from sklearn.preprocessing import StandardScaler

df: pl.DataFrame = pl.read_csv("./hero_stats.csv")

hero_names = df["hero"].to_list()
featchers = df.drop(["hero", "true_role"])

s: StandardScaler = StandardScaler()
X_scaled = s.fit_transform(featchers)

best_k = 3
best_score = -1
best_labels = None

max_k = min(8, len(df) - 1)  # максимум групп для перебора
for k in range(2, max_k + 1):
    kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
    labels = kmeans.fit_predict(X_scaled)
    score = silhouette_score(X_scaled, labels)
    if score > best_score:
        best_score = score
        best_k = k
        best_labels = labels

df.with_columns(best_labels.alias("auto_group"))

# 4. Считаем матрицу расстояний между всеми героями
dist_matrix = euclidean_distances(X_scaled)

# Сколько похожих героев выводить для каждого персонажа
TOP_N = 3

heroes_similarity = []
for i, name in enumerate(hero_names):
    # Собираем (индекс_другого_героя, расстояние), исключая самого себя
    distances = [(j, dist_matrix[i][j]) for j in range(len(hero_names)) if i != j]
    # Сортируем от самого близкого к самому далекому
    distances.sort(key=lambda x: x[1])

    similar_list = []
    for j, dist in distances[:TOP_N]:
        # Переводим расстояние в понятный процент схожести (от 0 до 100)
        similarity_pct = round(float(1 / (1 + dist) * 100), 1)
        similar_list.append(
            {"hero": hero_names[j], "similarity_percent": similarity_pct}
        )

    heroes_similarity.append(
        {
            "hero": name,
            "auto_group": int(df.loc[i, "auto_group"]),
            "similar_heroes": similar_list,
        }
    )

# Группируем список всех героев по найденным группам
groups = {}
for group_id, group_df in df.groupby("auto_group"):
    groups[f"group_{int(group_id)}"] = group_df["name"].tolist()

# 5. Сохраняем всё в JSON
result = {
    "optimal_groups_count": best_k,
    "groups": groups,
    "heroes_similarity": heroes_similarity,
}

with open("deadlock_similar_heroes.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=4)

print(
    f"Готово! Найдено оптимальных групп: {best_k}. Результат в deadlock_similar_heroes.json"
)
