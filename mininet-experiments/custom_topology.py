from mininet.topo import Topo

class CustomTopo(Topo):
    def build(self):
        # Create the switches
        s1 = self.addSwitch('s1')
        s2 = self.addSwitch('s2')

        # Create the four hosts
        h1 = self.addHost('h1')
        h2 = self.addHost('h2')
        h3 = self.addHost('h3')
        h4 = self.addHost('h4')

        # Connect hosts to their switches
        self.addLink(h1, s1)
        self.addLink(h2, s1)
        self.addLink(h3, s2)
        self.addLink(h4, s2)

        # Connect the switches
        self.addLink(s1, s2)

# Make the topology available to Mininet CLI
topos = {'custom': lambda: CustomTopo()}
