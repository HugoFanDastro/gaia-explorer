import plotly.graph_objects as go
from config.settings import GAIA_RELEASE

def show_map(stars):
    number_of_sources = len(stars)

    marker_size = max(
        0.8,
        min(
            2.5,
            2.5 * (10000 / max(number_of_sources, 1)) ** (1 / 3)
        )
    )

    print(f"Taille des points : {marker_size:.2f}")

    fig = go.Figure()

    known = stars[stars["bp_rp"].notna()]
    unknown = stars[stars["bp_rp"].isna()]

    for group, name, color in [
        (known, "Sources avec indice de couleur", known["bp_rp"]),
        (unknown, "Couleur inconnue", "gray")
    ]:

        fig.add_trace(go.Scatter3d(
            x=group["x"],
            y=group["y"],
            z=group["z"],
            mode="markers",
            name=name,
            marker=dict(
                size=marker_size,
                color=color,
                colorscale=[
                    [0, "#729dff"],
                    [0.35, "#ffffff"],
                    [0.65, "#ffce80"],
                    [1, "#ff6940"]
                ],
                cmin=-0.5,
                cmax=4,
                opacity=0.85
            ),
            customdata=group[
                ["distance_pc", "phot_g_mean_mag", "bp_rp"]
            ].to_numpy(),
            text=group["source_id"].astype(str),
            hovertemplate=(
                f"Gaia {GAIA_RELEASE} : %{{text}}<br>"
                "Distance : %{customdata[0]:.2f} pc<br>"
                "Magnitude G : %{customdata[1]:.2f}<br>"
                "BP-RP : %{customdata[2]:.2f}"
                "<extra></extra>"
            )
        ))

    fig.add_trace(go.Scatter3d(
        x=[0],
        y=[0],
        z=[0],
        mode="markers+text",
        name="Soleil",
        text=["Soleil"],
        textposition="top center",
        marker=dict(
            size=7,
            color="#ffdd00"
        )
    ))

    fig.update_layout(
        title=f"GAIA Explorer | {GAIA_RELEASE} | {len(stars)} sources",
        template="plotly_dark",
        paper_bgcolor="#050810",
        scene=dict(
            bgcolor="#050810",
            xaxis_title="X (pc)",
            yaxis_title="Y (pc)",
            zaxis_title="Z (pc)",
            aspectmode="data"
        ),
        margin=dict(l=0, r=0, b=0, t=45)
    )

    fig.show(renderer="browser")
