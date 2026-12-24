// Only browser-owned session IDs are listed; no global database session listing.
class SessionStore {
    constructor(storage) {
        this.storage = storage;
        this.key = 'edurag.sessions.v1';
        this.sessions = [];
        this.active = null;
        try {
            const saved = JSON.parse(storage.getItem(this.key) || 'null');
            if (saved && Array.isArray(saved.sessions)) {
                const seen = new Set();
                this.sessions = saved.sessions.filter(s => {
                    if (!s || typeof s.id !== 'string' || !/^[\w-]{1,36}$/.test(s.id) || seen.has(s.id)) return false;
                    seen.add(s.id);
                    return true;
                });
                this.active = this.sessions.some(s => s.id === saved.active)
                    ? saved.active : this.sessions[0]?.id || null;
            }
        } catch (_) { this.unavailable = true; }
    }
    save() {
        try {
            this.storage.setItem(this.key, JSON.stringify({sessions: this.sessions, active: this.active}));
            this.unavailable = false;
        } catch (_) { this.unavailable = true; }
    }
    add(id) {
        if (!this.sessions.some(s => s.id === id)) {
            this.sessions.unshift({id, title: '', count: 0});
        }
        this.active = id;
        this.save();
    }
    select(id) { this.active = id; this.save(); }
    update(id, values) {
        const session = this.sessions.find(s => s.id === id);
        if (session) Object.assign(session, values);
        this.save();
    }
}
if (typeof module !== 'undefined') module.exports = SessionStore;
