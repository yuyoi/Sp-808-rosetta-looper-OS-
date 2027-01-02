name = 'Limit + clip'
y = x * (1 - prev(env))
up = 0.5 + 0.5 * clip(2 * y - 2)
dn = 0.5 + 0.5 * clip(-2 * y - 2)
env = 0.99994 * prev(env) + 0.25 * up + 0.25 * dn
out = 0.4 * y + 0.3 * clip(2 * y)
