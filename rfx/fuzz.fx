name = 'Fuzz'
y = tanh(x * 12)
low = prev(low) + 0.4 * (y - prev(low))
out = 0.5 * low
