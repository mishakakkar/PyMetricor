class ProjectContext:
    """
    Shared state across all passes.
    Acts like a singleton during one analysis run.
    """
    def __init__(self, source_files):
        self.source_files = source_files  # list[str]
        self.tokens       = {}            # {file: token_info}
        self.asts         = {}            # {file: ast_node}
        self.symbols      = {}            # {file: symbol_table}
        self.cfgs         = {}            # {file: cfg_graph}
        self.dataflow     = {}            # {file: dataflow_info}
        self.metrics      = {}            # {file: metrics}
        self.dependencies = {}            # cross-file info
        self.scores       = {}            # final scoring results

    def Summary(self):
        return {
            "files": len(self.source_files),
            "metrics": {f: m for f, m in self.metrics.items()},
            "scores": self.scores,
        }
