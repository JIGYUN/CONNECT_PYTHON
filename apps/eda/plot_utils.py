import matplotlib.pyplot as plt

def bar_plot(series, title: str, xlabel: str, ylabel: str, out_path: str):
    plt.figure(figsize=(6,4))
    series.plot(kind="bar")
    plt.title(title)
    plt.xlabel(xlabel)
    plt.ylabel(ylabel)
    plt.tight_layout()
    plt.savefig(out_path)
    plt.close()