"""Try the tuned model: python -m finetuning.predict "clause text" """

import sys

from finetuning.model import ADAPTER, load_model, load_tokenizer, predict

if __name__ == "__main__":
    print(predict(load_model(ADAPTER), load_tokenizer(), sys.argv[1:])[0])
