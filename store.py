"""The only file that talks to the database (Supabase)."""


class SupabaseStore:
    def __init__(self, url, key):
        from supabase import create_client
        self.db = create_client(url, key)

    def get(self, sid):
        r = self.db.table("students").select("*").eq("id", sid).limit(1).execute()
        return r.data[0] if r.data else None

    def all(self, columns="*"):
        return self.db.table("students").select(columns).execute().data

    def insert(self, record):
        self.db.table("students").insert(record).execute()

    def update(self, sid, fields):
        self.db.table("students").update(fields).eq("id", sid).execute()

    def delete(self, sid):
        self.db.table("students").delete().eq("id", sid).execute()
