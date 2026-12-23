module.exports = {
  async ticket({ id }, context) {
    return context.db.tickets.find(id);
  },
  async close_ticket({ id }, context) {
    await context.db.tickets.update(id, { open: false });
    return "closed";
  },
  async notify({ channel, note }, context) {
    await context.bus.publish(channel, note);
    return "sent";
  },
  async history({ id }, context) {
    const rows = await context.db.events.where({ ticket: id });
    return rows.slice(-10);
  },
};
