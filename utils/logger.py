import logging
import sys

class AutoExitLogger(logging.Logger):
    def Critical(self, msg, *args, **kwargs):
        super().critical(msg, *args, **kwargs)
        sys.exit(1)

    def Fatal(self, msg, *args, **kwargs):
        self.Critical(msg, *args, **kwargs)  # Alias

    def Error(self, msg, *args, **kwargs):
        super().error(msg, *args, **kwargs)

    def Warning(self, msg, *args, **kwargs):
        super().warning(msg, *args, **kwargs)

    def Info(self, msg, *args, **kwargs):
        super().info(msg, *args, **kwargs)

    def Debug(self, msg, *args, **kwargs):
        super().debug(msg, *args, **kwargs)

# Setup function
def InitLogger(name = "PyMetricor") -> AutoExitLogger:
    logging.setLoggerClass(AutoExitLogger)

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(logging.Formatter("[%(levelname)s] %(asctime)s - %(message)s", "%Y-%m-%d %H:%M:%S"))

    return logger

# Usage
logger = InitLogger()