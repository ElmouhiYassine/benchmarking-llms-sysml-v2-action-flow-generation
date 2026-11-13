import requests


class LocalLLMClient:
    def __init__(
        self,
        model_name="gemma3:27b",
        temperature=0.0,
        keep_alive=None,
        num_ctx=None,
        num_predict=None,
        seed=None,
    ):
        self.model_name = model_name
        self.temperature = temperature
        self.keep_alive = keep_alive
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        self.seed = seed

    def generate(self, prompt):
        return self.generate_with_metadata(prompt)["response"]

    def generate_with_metadata(self, prompt):
        options = {
            "temperature": self.temperature,
        }
        if self.num_ctx is not None:
            options["num_ctx"] = self.num_ctx
        if self.num_predict is not None:
            options["num_predict"] = self.num_predict
        if self.seed is not None:
            options["seed"] = self.seed
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": self.model_name,
                "prompt": prompt,
                "stream": False,
                "options": options,
                **(
                    {"keep_alive": self.keep_alive}
                    if self.keep_alive is not None
                    else {}
                ),
            },
        )

        response.raise_for_status()

        return response.json()