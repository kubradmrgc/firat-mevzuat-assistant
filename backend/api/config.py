from answering.config import AnswerSettings


class ApiSettings(AnswerSettings):
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    # Arayüzün açıldığı adresler. Widget aynı sunucudan iframe ile geldiği için sitede ayrıca gerekmez.
    allowed_origins: list[str] = ["http://localhost:5173"]
    # Nginx arkasında gerçek istemci adresi bu adreslerden gelen X-Forwarded-For başlığından okunur.
    trusted_proxies: str = "127.0.0.1"
    # Bir istemcinin dakikada sorabileceği soru sayısı; önbellekten dönen yanıtlar da sayılır.
    rate_limit_per_minute: int = 10
    max_question_length: int = 500
    answer_cache_size: int = 500
    # Yanıtlanan ve sırada bekleyen soruların üst sınırı; aşılırsa yeni soru 503 ile hemen reddedilir.
    max_waiting: int = 20
